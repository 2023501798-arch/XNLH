# -*- coding: utf-8 -*-
"""
影子实盘执行主引擎 (Shadow Pipeline Engine with MAE/MFE Tracking)
=============================================================================
核心原则:
1. 实盘代码第一行永远是获取进程锁 (Process Lock), 没有锁不启动
2. 系统内部统一 UTC 时区, 绝不允许本地时区混入
3. 状态变动 (开仓、平仓、最高价/最低价极值更新) 立即在下一行持久化写入 SQLite
4. 资金配置采用保守阶梯 (Top1 30%, Top2 25%, Top3 20%, 恒定 25% 现金防御垫)
5. 开盘防接盘执行器 (AntiTrapFilter):
   - Gap <= 0.5% 直接入场
   - 0.5% < Gap < 3.0% 必须等待 15 分钟 (13:45 UTC) VWAP/Open/Volume 三重确认
   - Gap >= 3.0% 坚决取消
6. 全生命周期记录 MAE (最大浮亏) / MFE (最大浮盈) / 实际落袋收益
"""

import sys
import os
import json
import sqlite3
import time
import uuid
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Any, Optional

# 兼容本地和服务器两种 sys.path 寻径
_TRADING_DIR = os.path.dirname(os.path.abspath(__file__))
if _TRADING_DIR not in sys.path:
    sys.path.insert(0, _TRADING_DIR)

try:
    from trading.execution_filter import AntiTrapExecutionFilter
except ImportError:
    from execution_filter import AntiTrapExecutionFilter

try:
    from selection.position_sizer import PositionSizer
except ImportError:
    _QUANT_DIR = os.path.join(_TRADING_DIR, '..')
    if _QUANT_DIR not in sys.path:
        sys.path.insert(0, _QUANT_DIR)
    from selection.position_sizer import PositionSizer

class ShadowPipelineEngine:
    """
    v3.0 影子/实盘管道主状态机

    工作模式:
      shadow: 虚拟撮合, 7-10 天验证后切换 real
      real:   小资金实盘 (190 USDT, 2x 杠杆)

    核心参数 (v3.0 冻结):
      trailing_sl = 3.5%    移动止损
      fixed_sl    = 5.0%    硬止损 (回撤对齐)
      hold_days = 5        持仓 5 个交易日
      max_positions = 5    最大同时持仓 (激进满仓)
      leverage = 1.0x      纯现货无杠杆
    """

    # v3.0 激进 5 槽位满仓版 (40/30/20) + 1.0x 纯现货无杠杆
    TRAILING_SL = 0.035
    FIXED_SL = 0.05         # 硬止损 5% (与回测 SWING_V30 对齐)
    HOLD_DAYS = 5
    MAX_POSITIONS = 5
    LEVERAGE = 1.0
    FEE_TAKER = 0.0007    # 单边 taker 0.07%
    FEE_TOTAL_ROUNDTRIP = 0.0014  # 双边
    MIN_SLOT_BUDGET = 5.0  # 最小开仓预算 (525U 本金: 40% = $210, 远超此阈值)

    def __init__(self,
                 db_path: str = None,
                 taxonomy_path: str = None,
                 initial_capital: float = 10000.0,
                 mode: str = 'shadow'):
        # 数据库路径 — 默认使用 trading_log.db (与实盘 engine 共享)
        if db_path is None:
            _env_dir = os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data')
            db_path = os.path.join(_env_dir, 'trading_log.db')
        self.db_path = db_path
        # taxonomy 路径 — 默认从模块相对路径查找
        if taxonomy_path is None:
            taxonomy_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                         'data', 'expanded_100_taxonomy.json')
        self.taxonomy_path = taxonomy_path
        self.capital = initial_capital
        self.cash = initial_capital
        self.mode = mode
        self.peak_equity = initial_capital
        self.consecutive_losses = 0
        self.kill_switch_active = False

        self.filter = AntiTrapExecutionFilter()
        self.sizer = PositionSizer()

        self._init_db()
        self._load_state()

    def _init_db(self):
        """初始化影子实盘数据库表 (含 MAE / MFE 跟踪字段)"""
        os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=30)
        cursor = conn.cursor()
        
        # 1. 活跃持仓表 (v3.0: 新增 mode 列区分 shadow/real)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS shadow_active_positions (
                symbol TEXT PRIMARY KEY,
                entry_date TEXT,
                entry_price REAL,
                shares REAL,
                budget REAL,
                highest_price REAL,
                lowest_price REAL,
                mfe_pct REAL,
                mae_pct REAL,
                hold_days INTEGER,
                entry_gap_pct REAL,
                vwap_status TEXT,
                last_updated TEXT,
                mode TEXT DEFAULT 'shadow'
            )
        ''')
        # 兼容旧表: 若无 mode 列则添加
        try:
            cursor.execute('ALTER TABLE shadow_active_positions ADD COLUMN mode TEXT DEFAULT "shadow"')
        except sqlite3.OperationalError:
            pass  # 列已存在
        
        # 2. 已完成交易全真流水账本 (含 MAE/MFE 归因)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS shadow_trade_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT,
                entry_date TEXT,
                exit_date TEXT,
                entry_price REAL,
                exit_price REAL,
                shares REAL,
                pnl_pct REAL,
                pnl_usd REAL,
                mfe_pct REAL,
                mae_pct REAL,
                hold_days INTEGER,
                entry_gap_pct REAL,
                vwap_status TEXT,
                exit_reason TEXT,
                created_at TEXT
            )
        ''')
        
        # 3. 每日 NAV 与风控快照
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS shadow_daily_nav (
                date TEXT PRIMARY KEY,
                total_nav REAL,
                cash REAL,
                positions_value REAL,
                drawdown_pct REAL,
                active_count INTEGER,
                created_at TEXT
            )
        ''')
        
        # 4. 引擎状态表 (v3.0)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS pipeline_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        conn.commit()
        conn.close()

    def _load_state(self):
        """从数据库恢复当前持仓与资金状态"""
        conn = sqlite3.connect(self.db_path, timeout=30)
        cursor = conn.cursor()

        cursor.execute("SELECT symbol, entry_date, entry_price, shares, budget, highest_price, lowest_price, mfe_pct, mae_pct, hold_days, entry_gap_pct, vwap_status FROM shadow_active_positions WHERE mode = ?", (self.mode,))
        rows = cursor.fetchall()

        self.positions = {}
        allocated_budget = 0.0
        for r in rows:
            self.positions[r[0]] = {
                'symbol': r[0],
                'entry_date': r[1],
                'entry_price': r[2],
                'shares': r[3],
                'budget': r[4],
                'highest_price': r[5],
                'lowest_price': r[6],
                'mfe_pct': r[7],
                'mae_pct': r[8],
                'hold_days': r[9],
                'entry_gap_pct': r[10],
                'vwap_status': r[11]
            }
            allocated_budget += r[4]

        self.cash = max(0.0, self.capital - allocated_budget)

        # 恢复引擎状态
        try:
            cursor.execute("SELECT key, value FROM pipeline_state")
            for key, value in cursor.fetchall():
                if key == 'capital':
                    self.capital = float(value)
                elif key == 'peak_equity':
                    self.peak_equity = float(value)
                elif key == 'consecutive_losses':
                    self.consecutive_losses = int(value)
                elif key == 'kill_switch_active':
                    self.kill_switch_active = (value == '1')
        except sqlite3.OperationalError:
            pass  # 表不存在时忽略

        conn.close()

    def update_intraday_prices(self, current_prices: Dict[str, Dict[str, float]], cur_utc_str: str):
        """
        盘中逐 Bar 刷新最高价/最低价极值，动态更新 MAE/MFE，并评估 3.5% 移动锁盈/止损
        :param current_prices: {symbol: {'high': ..., 'low': ..., 'close': ...}}
        """
        conn = sqlite3.connect(self.db_path, timeout=30)
        cursor = conn.cursor()

        closed_symbols = []
        for sym, pos in list(self.positions.items()):
            if sym not in current_prices: continue

            p_data = current_prices[sym]
            c_high = p_data.get('high', pos['entry_price'])
            c_low = p_data.get('low', pos['entry_price'])
            c_close = p_data.get('close', pos['entry_price'])

            # 1. 刷新历史极值
            if c_high > pos['highest_price']: pos['highest_price'] = c_high
            if c_low < pos['lowest_price']: pos['lowest_price'] = c_low

            pos['mfe_pct'] = (pos['highest_price'] / pos['entry_price'] - 1.0) * 100.0
            pos['mae_pct'] = (pos['lowest_price'] / pos['entry_price'] - 1.0) * 100.0

            # 2. 检查止损 (硬止损优先 → 移动止损 → 超时)
            is_stopped = False
            exit_price = c_close
            exit_reason = ''

            # 2a. 硬止损 5% (自入场价回撤, 兜底防线)
            if (c_low / pos['entry_price'] - 1.0) <= -self.FIXED_SL:
                is_stopped = True
                exit_price = pos['entry_price'] * (1.0 - self.FIXED_SL)
                exit_reason = 'HARD_SL'
            # 2b. 移动止损 3.5% (自最高价回撤, 核心锁盈)
            elif (c_low / pos['highest_price'] - 1.0) <= -self.TRAILING_SL:
                is_stopped = True
                exit_price = pos['highest_price'] * (1.0 - self.TRAILING_SL)
                exit_reason = 'TRAILING_STOP'
            # 2c. 5D 超时平仓
            elif pos['hold_days'] >= self.HOLD_DAYS:
                is_stopped = True
                exit_price = c_close
                exit_reason = '5D_TIMEOUT'

            if is_stopped:
                # 执行平仓与资金回补
                pos_val = pos['shares'] * exit_price
                fee = pos_val * self.FEE_TAKER
                net_val = pos_val - fee
                self.cash += net_val

                realized_pnl_pct = (exit_price / pos['entry_price'] - 1.0 - self.FEE_TOTAL_ROUNDTRIP) * 100.0
                realized_pnl_usd = net_val - pos['budget']

                # 连亏计数
                if realized_pnl_usd < 0:
                    self.consecutive_losses += 1
                else:
                    self.consecutive_losses = 0

                # 记录到平仓流水表
                cursor.execute('''
                    INSERT INTO shadow_trade_records (
                        symbol, entry_date, exit_date, entry_price, exit_price,
                        shares, pnl_pct, pnl_usd, mfe_pct, mae_pct,
                        hold_days, entry_gap_pct, vwap_status, exit_reason, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    sym, pos['entry_date'], cur_utc_str, pos['entry_price'], exit_price,
                    pos['shares'], realized_pnl_pct, realized_pnl_usd, pos['mfe_pct'], pos['mae_pct'],
                    pos['hold_days'], pos['entry_gap_pct'], pos['vwap_status'], exit_reason, cur_utc_str
                ))

                cursor.execute("DELETE FROM shadow_active_positions WHERE symbol = ?", (sym,))
                closed_symbols.append(sym)
            else:
                # 实时更新活跃持仓的 MAE / MFE
                cursor.execute('''
                    UPDATE shadow_active_positions
                    SET highest_price = ?, lowest_price = ?, mfe_pct = ?, mae_pct = ?, last_updated = ?
                    WHERE symbol = ?
                ''', (pos['highest_price'], pos['lowest_price'], pos['mfe_pct'], pos['mae_pct'], cur_utc_str, sym))

        # 保存引擎状态
        self._save_state_internal(cursor)
        conn.commit()
        conn.close()

        for s in closed_symbols:
            del self.positions[s]

    def execute_premarket_signals(self,
                                  candidates: List[Dict[str, Any]],
                                  open_quotes: Dict[str, float],
                                  bars_15m: Optional[Dict[str, Dict[str, Any]]] = None,
                                  cur_utc_str: str = ""):
        """
        开盘执行流水线:
        - 调用 PositionSizer 保守阶梯计算目标仓位
        - 调用 AntiTrapExecutionFilter 判定开盘跳空与 15M VWAP 状态
        - 满足条件即行落单并持久化到 shadow_active_positions
        """
        if not candidates or len(self.positions) >= self.MAX_POSITIONS:
            return

        avail_slots = self.MAX_POSITIONS - len(self.positions)
        valid_cands = [c for c in candidates if c['symbol'] not in self.positions]

        # 1. 激进阶梯仓位配置 (Top1 40%, Top2 30%, Top3 20%)
        weighted_cands = self.sizer.calculate_weights(
            valid_cands, mode='aggressive_stepped', max_slots=avail_slots,
            leverage=self.LEVERAGE
        )

        conn = sqlite3.connect(self.db_path, timeout=30)
        cursor = conn.cursor()

        current_nav = self.cash + sum(pos['shares'] * pos['entry_price'] for pos in self.positions.values())

        for c in weighted_cands:
            sym = c['symbol']
            prev_close = c.get('prev_close', 0.0)
            open_p = open_quotes.get(sym, 0.0)
            if open_p <= 0 or prev_close <= 0: continue

            # 2. 评估防接盘过滤器
            action, gap_pct = self.filter.evaluate_initial_gap(open_p, prev_close, sym)
            vwap_status = 'DIRECT_BUY'

            if action == 'CANCEL_OVERHEAT':
                print(f"[AntiTrap] {sym} CANCELLED: Gap +{gap_pct:.2f}% exceeds +3.0% threshold (Avoid Overheating)")
                continue

            elif action == 'WAIT_15M_VWAP':
                if not bars_15m or sym not in bars_15m:
                    print(f"[AntiTrap] {sym} PENDING: Gap +{gap_pct:.2f}% waiting for 15M VWAP bar confirmation")
                    continue
                bar_15m = bars_15m[sym]
                avg_vol = c.get('avg_15m_vol', 0.0)
                is_approved, reason = self.filter.evaluate_15m_confirmation(open_p, bar_15m, avg_vol, sym)
                if not is_approved:
                    print(f"[AntiTrap] {sym} REJECTED by 15M VWAP filter: {reason}")
                    continue
                vwap_status = '15M_VWAP_APPROVED'
                open_p = bar_15m.get('close', open_p)  # 以 15M 确认后的价格入场

            # 3. 预算与开仓
            slot_budget = current_nav * c['weight']
            if slot_budget > self.cash: slot_budget = self.cash * 0.95
            if slot_budget < self.MIN_SLOT_BUDGET: break

            fee = slot_budget * self.FEE_TAKER
            shares = (slot_budget - fee) / open_p
            self.cash -= slot_budget

            pos_dict = {
                'symbol': sym,
                'entry_date': cur_utc_str,
                'entry_price': open_p,
                'shares': shares,
                'budget': slot_budget,
                'highest_price': open_p,
                'lowest_price': open_p,
                'mfe_pct': 0.0,
                'mae_pct': 0.0,
                'hold_days': 0,
                'entry_gap_pct': gap_pct,
                'vwap_status': vwap_status
            }

            self.positions[sym] = pos_dict
            cursor.execute('''
                INSERT OR REPLACE INTO shadow_active_positions (
                    symbol, entry_date, entry_price, shares, budget,
                    highest_price, lowest_price, mfe_pct, mae_pct,
                    hold_days, entry_gap_pct, vwap_status, last_updated, mode
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                sym, cur_utc_str, open_p, shares, slot_budget,
                open_p, open_p, 0.0, 0.0, 0, gap_pct, vwap_status, cur_utc_str, self.mode
            ))
            print(f"[ShadowFill] BUY {sym} | Shares: {shares:.2f} @ ${open_p:.2f} | Gap: {gap_pct:+.2f}% | Status: {vwap_status}")

        conn.commit()
        conn.close()

    def increment_hold_days(self):
        """每日收盘后递增所有持仓的交易日计数"""
        conn = sqlite3.connect(self.db_path, timeout=30)
        cursor = conn.cursor()
        for sym, pos in self.positions.items():
            pos['hold_days'] += 1
            cursor.execute(
                'UPDATE shadow_active_positions SET hold_days = ? WHERE symbol = ?',
                (pos['hold_days'], sym)
            )
        conn.commit()
        conn.close()

    def save_daily_nav(self, date_str: str):
        """记录每日 NAV 快照"""
        positions_value = sum(pos['shares'] * pos['entry_price'] for pos in self.positions.values())
        total_nav = self.cash + positions_value
        drawdown = (total_nav / self.peak_equity - 1.0) * 100.0 if self.peak_equity > 0 else 0.0
        if total_nav > self.peak_equity:
            self.peak_equity = total_nav

        conn = sqlite3.connect(self.db_path, timeout=30)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT OR REPLACE INTO shadow_daily_nav (date, total_nav, cash, positions_value, drawdown_pct, active_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (date_str, total_nav, self.cash, positions_value, drawdown, len(self.positions), datetime.now(timezone.utc).isoformat()))
        self._save_state_internal(cursor)
        conn.commit()
        conn.close()

    MAX_DRAWDOWN_PCT = 0.20  # 最大回撤 20% 熔断 (与 strategy_config.py 对齐)

    def check_kill_switch(self) -> bool:
        """检查熔断条件: 连亏 3 笔 或 回撤超 20%"""
        if self.consecutive_losses >= 3:
            self.kill_switch_active = True
            print(f"[KILL_SWITCH] Activated: consecutive_losses={self.consecutive_losses}")
            return True
        current_nav = self.cash + sum(pos['shares'] * pos['entry_price'] for pos in self.positions.values())
        if self.peak_equity > 0:
            dd = (current_nav / self.peak_equity - 1.0)
            if dd <= -self.MAX_DRAWDOWN_PCT:
                self.kill_switch_active = True
                print(f"[KILL_SWITCH] Activated: drawdown={dd:.2%}")
                return True
        return False

    def reset_kill_switch(self):
        """重置熔断 (手动或冷却后)"""
        self.kill_switch_active = False
        self.consecutive_losses = 0
        conn = sqlite3.connect(self.db_path, timeout=30)
        cursor = conn.cursor()
        self._save_state_internal(cursor)
        conn.commit()
        conn.close()

    def _save_state_internal(self, cursor):
        """将引擎状态写入 pipeline_state 表"""
        for key, value in [
            ('capital', str(self.capital)),
            ('peak_equity', str(self.peak_equity)),
            ('consecutive_losses', str(self.consecutive_losses)),
            ('kill_switch_active', '1' if self.kill_switch_active else '0'),
        ]:
            cursor.execute(
                'INSERT OR REPLACE INTO pipeline_state (key, value, updated_at) VALUES (?, ?, ?)',
                (key, value, datetime.now(timezone.utc).isoformat())
            )

    def get_portfolio_summary(self) -> Dict[str, Any]:
        """获取当前组合摘要"""
        positions_value = sum(pos['shares'] * pos['entry_price'] for pos in self.positions.values())
        total_nav = self.cash + positions_value
        return {
            'mode': self.mode,
            'total_nav': round(total_nav, 2),
            'cash': round(self.cash, 2),
            'positions_value': round(positions_value, 2),
            'active_positions': len(self.positions),
            'consecutive_losses': self.consecutive_losses,
            'kill_switch': self.kill_switch_active,
            'positions': {sym: {**pos, 'mfe_pct': round(pos['mfe_pct'], 2), 'mae_pct': round(pos['mae_pct'], 2)}
                          for sym, pos in self.positions.items()}
        }
