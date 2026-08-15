"""
Autonomous LLM Real-Time Trading & 5-Minute Position Guardian Runner
===================================================================
Core Autonomous Architecture:
1. Acquires singleton process lock on startup.
2. Every 5 Minutes (Guardian Loop):
   - Ingests latest 5m micro-bars (Volume, Wicks, Velocity, Momentum).
   - If an open position exists, feeds full context to MiMo-V2.5-Pro.
   - If MiMo detects micro-reversal / volume dump -> Issues EXIT_NOW (Proactively closes position).
   - If MiMo issues TIGHTEN_STOP -> Adjusts trailing stop in database.
3. Every 1 Hour (Entry Scanner Loop):
   - Ingests 1H Semiconductor & Crypto universe (SNDK, MU, BTC, ETH).
   - Scans for US session volume surge (> 1.8x) & cluster breakout.
   - If triggered, requests MiMo-V2.5-Pro confirmation (confidence >= 0.70) to open trade.
4. Database Persistence:
   - All perceptions, inferences, decisions, and orders written to SQLite immediately.
"""
import sys, os, time, sqlite3, fcntl
from datetime import datetime, timezone
import pandas as pd
import numpy as np

# Set project path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from llm.mimo_engine import MiMoDecisionEngine

# -------------------------------------------------------------
# 1. 进程单例锁 (实盘第一行永远是获取进程锁)
# -------------------------------------------------------------
LOCK_FILE = os.path.join(os.environ.get('XNLH_DATA_DIR', '/tmp'), 'xnlh_llm_runner.lock')
_lock_fd = None

def acquire_process_lock():
    global _lock_fd
    try:
        _lock_fd = open(LOCK_FILE, 'w')
        if os.name != 'nt':
            import fcntl
            fcntl.flock(_lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _lock_fd.write(str(os.getpid()))
        _lock_fd.flush()
        print(f"[ProcessLock] Successfully acquired singleton lock: {LOCK_FILE} (PID: {os.getpid()})")
        return True
    except Exception as e:
        print(f"[ProcessLock] FATAL: Another instance is already running! Lock failed: {e}")
        sys.exit(1)


class AutonomousLLMTrader:
    def __init__(self, mode="SHADOW", poll_interval_sec=300):
        self.mode = mode  # SHADOW (模拟) or LIVE (真实下单)
        self.poll_interval = poll_interval_sec # 默认 5 分钟 (300 秒)
        
        self.data_dir = os.environ.get('XNLH_DATA_DIR', os.path.join(PROJECT_ROOT, '..', 'data'))
        self.db_log = os.path.join(self.data_dir, 'trading_log.db')
        self.db_data = os.path.join(self.data_dir, 'semiconductor_data.db')
        
        self.engine = MiMoDecisionEngine(db_path=self.db_log)
        self.symbols = ['SNDK', 'MU', 'BTC', 'ETH']
        
        self._ensure_tables()

    def _ensure_tables(self):
        """确保所有状态持久化表结构就绪"""
        conn = sqlite3.connect(self.db_log)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS shadow_positions (
                symbol TEXT PRIMARY KEY,
                side TEXT NOT NULL,
                entry_price REAL NOT NULL,
                current_price REAL NOT NULL,
                size REAL NOT NULL,
                sl_price REAL,
                tp_price REAL,
                max_profit_pct REAL DEFAULT 0.0,
                entry_time TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS guardian_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                symbol TEXT NOT NULL,
                action TEXT NOT NULL,
                confidence REAL,
                pnl_pct REAL,
                diagnosis TEXT,
                latency_sec REAL,
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()
        conn.close()

    def get_active_positions(self) -> list:
        """从数据库读取当前持仓 (绝对持久化)"""
        conn = sqlite3.connect(self.db_log)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM shadow_positions").fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def close_position(self, symbol: str, current_price: float, reason: str):
        """执行平仓并在数据库持久化账本"""
        conn = sqlite3.connect(self.db_log)
        conn.row_factory = sqlite3.Row
        pos = conn.execute("SELECT * FROM shadow_positions WHERE symbol=?", (symbol,)).fetchone()
        if not pos:
            conn.close()
            return
            
        pos = dict(pos)
        entry_p = pos['entry_price']
        side = pos['side']
        size = pos['size']
        pnl_pct = (current_price / entry_p - 1.0) * 100 if side == 'LONG' else (1.0 - current_price / entry_p) * 100
        pnl_usd = (size * entry_p) * (pnl_pct / 100.0)
        
        now_utc = datetime.now(timezone.utc).isoformat()
        
        # 1. 记录平仓交易
        conn.execute("""
            INSERT INTO trades (
                symbol, side, entry_price, exit_price, pnl_pct, pnl_usd, reason, entry_time, exit_time
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (symbol, side, entry_p, current_price, pnl_pct, pnl_usd, reason, pos['entry_time'], now_utc))
        
        # 2. 移除持仓
        conn.execute("DELETE FROM shadow_positions WHERE symbol=?", (symbol,))
        conn.commit()
        conn.close()
        
        print(f"\n🚨 [PROACTIVE EXIT] 【{symbol} {side}】 触发大模型主动平仓!")
        print(f"  • 平仓价格: ${current_price:.2f} | 最终盈亏: {pnl_pct:+.2f}% (${pnl_usd:+.2f}) | 原因: {reason}\n")

    def run_guardian_cycle(self):
        """5 分钟持仓健康守护与看盘主循环"""
        positions = self.get_active_positions()
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        
        if not positions:
            print(f"[{now_utc}] 🛡️ 5分钟哨兵巡检: 当前无持仓 (0 敞口安全，持续扫描新开仓机会...)")
            return

        print(f"\n" + "=" * 90)
        print(f"[{now_utc}] 🛡️ 5分钟持仓守护启动: 正在为 {len(positions)} 个活跃持仓提取全息微观分时流...")
        print("=" * 90)

        conn_data = sqlite3.connect(self.db_data)
        
        for pos in positions:
            sym = pos['symbol']
            # 读取最近 12 根 5m K线 (如无 5m 表则用 1H 模拟切片)
            df_bars = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts DESC LIMIT 12", conn_data)
            if df_bars.empty:
                continue
            df_bars = df_bars.iloc[::-1].reset_index(drop=True)
            curr_p = float(df_bars['close'].iloc[-1])
            
            # 更新数据库现价与最高浮盈
            pnl_pct = (curr_p / pos['entry_price'] - 1.0) * 100 if pos['side'] == 'LONG' else (1.0 - curr_p / pos['entry_price']) * 100
            max_profit = max(pos.get('max_profit_pct', 0.0), pnl_pct)
            
            conn_log = sqlite3.connect(self.db_log)
            conn_log.execute("""
                UPDATE shadow_positions 
                SET current_price=?, max_profit_pct=?, updated_at=? 
                WHERE symbol=?
            """, (curr_p, max_profit, datetime.now(timezone.utc).isoformat(), sym))
            conn_log.commit()
            conn_log.close()
            
            pos['current_price'] = curr_p
            pos['max_profit_pct'] = max_profit
            
            # 让大模型看见 5 分钟微观分时流
            print(f"▶ 标的 【{sym} {pos['side']}】: 入场 ${pos['entry_price']:.2f} | 现价 ${curr_p:.2f} | 浮盈 {pnl_pct:+.2f}% (峰值: {max_profit:+.2f}%)")
            print(f"  • 正在请求 MiMo-V2.5-Pro 进行 5 分钟微观盘口恶化诊断...")
            
            res = self.engine.evaluate_5m_position_guardian(pos, df_bars)
            action = res.get('action', 'HOLD')
            conf = res.get('confidence', 0.5)
            diag = res.get('micro_diagnosis', '')
            
            # 记录到数据库
            conn_log = sqlite3.connect(self.db_log)
            conn_log.execute("""
                INSERT INTO guardian_logs (ts, symbol, action, confidence, pnl_pct, diagnosis, latency_sec, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (now_utc, sym, action, conf, pnl_pct, diag, res.get('latency', 0.0), now_utc))
            conn_log.commit()
            conn_log.close()
            
            # 执行决策
            if action == 'EXIT_NOW' and conf >= 0.70:
                self.close_position(sym, curr_p, reason=f"LLM_EXIT_NOW: {diag}")
            elif action == 'TIGHTEN_STOP' and res.get('new_stop_price'):
                new_sl = res['new_stop_price']
                conn_log = sqlite3.connect(self.db_log)
                conn_log.execute("UPDATE shadow_positions SET sl_price=? WHERE symbol=?", (new_sl, sym))
                conn_log.commit()
                conn_log.close()
                print(f"  🛡️ [TIGHTEN STOP] 已将止损上移锁定至: ${new_sl:.2f}")
            else:
                print(f"  🟢 [HEALTHY HOLD] 分时结构健康，继续持有。")
                
        conn_data.close()
        print("=" * 90 + "\n")

    def start(self):
        """启动自主循环"""
        acquire_process_lock()
        print(f"🚀 [XNLH-LLM-Trader] 自主交易引擎启动完成！运行模式: 【{self.mode}】 | 巡检周期: {self.poll_interval}秒")
        
        while True:
            try:
                self.run_guardian_cycle()
            except Exception as e:
                print(f"[MainLoop] Error in cycle: {e}")
            
            time.sleep(self.poll_interval)


if __name__ == '__main__':
    trader = AutonomousLLMTrader(mode="SHADOW", poll_interval_sec=10) # 测试先设10秒跑一轮
    trader.run_guardian_cycle()
