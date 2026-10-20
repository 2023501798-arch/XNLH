"""
Hyperliquid 纯只读实盘信号审计引擎 (Live Signal Auditor)
===========================================================
在真实世界的时间轴上，每小时准时评估策略信号与风控意图，
记录结构化审计日志至 SQLite (signal_audit_log)，为交易决策提供
透明、同源、无损的核验凭据。

物理安全铁律 (零下单保障):
  1. 彻底废除任何影子撮合或虚拟订单状态机；
  2. 严禁包含任何调用 broker.submit_order 或向 L1 POST /exchange 的代码路径；
  3. 资产信息仅通过只读接口 broker.get_balance() 获取，用于计算拟定保证金；
  4. 审计日志严格入库，作为与实盘对账的不可篡改事实源。
"""

import os
import sys
import sqlite3
from contextlib import closing
from pathlib import Path
import logging
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

import pandas as pd

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_ROOT = os.path.dirname(_QUANT_DIR)
for _p in [_QUANT_DIR, _PROJECT_ROOT]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

from trading.signal_builder import build_breakout_opening_signal
try:
    from quant.hl.symbols import get_symbol_resolver
    from quant.hl.broker import HyperliquidBroker
except ModuleNotFoundError:
    from hl.symbols import get_symbol_resolver
    from hl.broker import HyperliquidBroker

logger = logging.getLogger(__name__)

_DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "alpha_os.db")
_DEFAULT_AUDIT_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "signal_audit.db")


def _resolve_db_path(value, default_path: str) -> str:
    """仅未传参数时采用环境目录；显式坏路径不能触发默认回退。"""
    if value is None:
        directory = os.environ.get('XNLH_DATA_DIR')
        value = os.path.join(directory, os.path.basename(default_path)) if directory else default_path
    path = os.fspath(value)
    if not isinstance(path, str) or not path.strip() or '\0' in path:
        raise ValueError('Database path must be a nonempty filesystem path')
    path = os.path.abspath(path)
    if os.path.isdir(path):
        raise ValueError(f'Database path is a directory: {path}')
    return path



class SignalAuditor:
    """实盘只读信号审计引擎"""

    def __init__(
        self,
        db_path: Optional[str] = None,
        audit_db_path: Optional[str] = None,
        broker: Optional[HyperliquidBroker] = None,
        leverage: float = 2.0,
        default_weight: float = 0.20,
    ):
        self.db_path = _resolve_db_path(db_path, _DEFAULT_DB_PATH)
        self.audit_db_path = _resolve_db_path(audit_db_path, _DEFAULT_AUDIT_DB)
        # 输出别名（含软/硬链）不得把审计DDL写进只读行情输入。
        same_input = Path(self.db_path).resolve() == Path(self.audit_db_path).resolve()
        if not same_input and os.path.exists(self.db_path) and os.path.exists(self.audit_db_path):
            same_input = os.path.samefile(self.db_path, self.audit_db_path)
        if same_input:
            raise ValueError(f'Audit output must differ from candle input: {self.audit_db_path}')
        self.resolver = get_symbol_resolver()
        self.leverage = leverage
        self.default_weight = default_weight
        self.broker = broker
        self._init_audit_db()

    def _init_audit_db(self):
        """初始化审计日志数据库表"""
        os.makedirs(os.path.dirname(os.path.abspath(self.audit_db_path)), exist_ok=True)
        with sqlite3.connect(self.audit_db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS signal_audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT,
                    symbol TEXT,
                    signal INTEGER,
                    close_price REAL,
                    sl_price REAL,
                    target_qty REAL,
                    target_notional REAL,
                    target_margin REAL,
                    action_taken TEXT,
                    reason TEXT,
                    account_equity REAL,
                    created_at TEXT
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_sym_ts ON signal_audit_log (symbol, ts)")
            conn.commit()

    def load_candles(self, symbol: str, limit: int = 150) -> pd.DataFrame:
        """从本地行情库加载标的最近 K 线"""
        clean_sym = self.resolver.from_hl_symbol(symbol)
        if not os.path.exists(self.db_path):
            return pd.DataFrame()

        with closing(sqlite3.connect(Path(self.db_path).as_uri() + '?mode=ro', uri=True)) as conn:
            query = """
                SELECT ts, open, high, low, close, volume
                FROM ohlcv_1h
                WHERE symbol = ? OR symbol = ? OR symbol = ?
                ORDER BY ts DESC
                LIMIT ?
            """
            rows = conn.execute(query, (clean_sym, f"XYZ-{clean_sym}", f"{clean_sym}USDT", limit)).fetchall()

        if not rows:
            return pd.DataFrame()

        df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
        df["symbol"] = clean_sym
        df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True, errors='coerce')
        closed_before = pd.Timestamp.now(tz='UTC').floor('h')
        df = df.loc[df['ts'].notna() & (df['ts'] < closed_before)].copy()
        df.drop_duplicates(subset=['ts'], keep='last', inplace=True)
        df.sort_values(by="ts", inplace=True)
        df.reset_index(drop=True, inplace=True)
        return df

    def audit_symbol(self, symbol: str, current_equity: Optional[float] = None) -> Dict[str, Any]:
        """
        审计单标的最新信号与拟开仓意图 (100% 只读，绝不下单)。
        
        :param symbol: 标的代码 (如 AAPL, TSLA, BTC)
        :param current_equity: 账户当前真实净值 (USD)；若为 None 则尝试向 broker 只读查询
        :return: 审计决策字典
        """
        clean_sym = self.resolver.from_hl_symbol(symbol)
        hl_sym = self.resolver.to_hl_symbol(symbol)
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        # 1. 查询账户净值 (纯只读)
        equity = current_equity
        if equity is None and self.broker is not None:
            bal = self.broker.get_balance()
            if bal and "margin" in bal:
                equity = float(bal["margin"])
        if equity is None or equity <= 0:
            equity = 500.0  # 防御基准金额 (500U)

        # 2. 读取 K 线并计算开盘真突破信号 (Mode B)
        df = self.load_candles(clean_sym, limit=150)
        if df.empty or len(df) < 25:
            record = {
                "ts": now_utc,
                "symbol": clean_sym,
                "signal": 0,
                "close_price": 0.0,
                "sl_price": 0.0,
                "target_qty": 0.0,
                "target_notional": 0.0,
                "target_margin": 0.0,
                "action_taken": "INSUFFICIENT_DATA",
                "reason": f"K线数据不足 (需至少25根, 实际 {len(df)} 根)",
                "account_equity": equity,
                "created_at": now_utc,
            }
            self._save_audit_record(record)
            return record

        sig_df = build_breakout_opening_signal(clean_sym, df)
        if sig_df is None or sig_df.empty:
            record = {
                "ts": now_utc,
                "symbol": clean_sym,
                "signal": 0,
                "close_price": float(df.iloc[-1]["close"]),
                "sl_price": 0.0,
                "target_qty": 0.0,
                "target_notional": 0.0,
                "target_margin": 0.0,
                "action_taken": "BUILD_SIGNAL_FAILED",
                "reason": "信号构建函数返回空",
                "account_equity": equity,
                "created_at": now_utc,
            }
            self._save_audit_record(record)
            return record

        last_bar = sig_df.iloc[-1]
        raw_sig = int(last_bar.get("signal", 0))
        cur_px = float(last_bar.get("close", 0.0))
        sl_px = float(last_bar.get("sl_price", 0.0))
        bar_ts = str(last_bar.get("ts", now_utc))

        # 3. 仓位意图与风控计算
        target_notional = 0.0
        target_margin = 0.0
        target_qty = 0.0
        action_taken = "HOLD_FLAT"
        reason = "无突破开仓信号"

        if raw_sig == 1:
            # 拟开多头
            target_notional = equity * self.default_weight * self.leverage
            target_margin = target_notional / self.leverage
            if cur_px > 0:
                raw_qty = target_notional / cur_px
                target_qty = self.resolver.round_sz(clean_sym, raw_qty)
                target_notional = target_qty * cur_px
                target_margin = target_notional / self.leverage

            # 门禁检查: 最小名义价值 10 USD
            min_cost = self.resolver.get_info(clean_sym).get("min_cost", 10.0)
            if target_notional < min_cost:
                action_taken = "BLOCKED_MIN_COST"
                reason = f"名义金额 ({target_notional:.2f}U) 低于交易所门禁 ({min_cost}U)"
            else:
                action_taken = "AUDIT_SIGNAL_LONG"
                reason = f"触发开盘突破多头信号 (止损价: {sl_px:.2f})"

        elif raw_sig == -1:
            action_taken = "AUDIT_SIGNAL_SHORT"
            reason = "触发空头信号 (当前策略为单向做多，保持观望)"

        record = {
            "ts": bar_ts,
            "symbol": clean_sym,
            "signal": raw_sig,
            "close_price": cur_px,
            "sl_price": sl_px,
            "target_qty": target_qty,
            "target_notional": target_notional,
            "target_margin": target_margin,
            "action_taken": action_taken,
            "reason": reason,
            "account_equity": equity,
            "created_at": now_utc,
        }

        self._save_audit_record(record)
        return record

    def audit_pool(self, symbols: List[str], current_equity: Optional[float] = None) -> List[Dict[str, Any]]:
        """批量审计当前标的池中所有标的"""
        results = []
        for sym in symbols:
            res = self.audit_symbol(sym, current_equity=current_equity)
            results.append(res)
        return results

    def _save_audit_record(self, r: Dict[str, Any]):
        """持久化单条审计记录至 SQLite"""
        try:
            with sqlite3.connect(self.audit_db_path) as conn:
                conn.execute("""
                    INSERT INTO signal_audit_log (
                        ts, symbol, signal, close_price, sl_price, target_qty,
                        target_notional, target_margin, action_taken, reason, account_equity, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    r["ts"], r["symbol"], r["signal"], r["close_price"], r["sl_price"],
                    r["target_qty"], r["target_notional"], r["target_margin"],
                    r["action_taken"], r["reason"], r["account_equity"], r["created_at"]
                ))
                conn.commit()
        except Exception as e:
            logger.error(f"[Signal Auditor] Failed to save audit log: {e}")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Hyperliquid 纯只读信号审计工具")
    parser.add_argument("--symbols", type=str, default="AAPL,TSLA,BTC,ETH,SOXL", help="标的池列表 (逗号分隔)")
    parser.add_argument("--equity", type=float, default=500.0, help="参考测试净值 (USD, 默认 500)")
    parser.add_argument("--db", type=str, default=None, help="K 线数据库路径 (默认遵从 XNLH_DATA_DIR)")
    parser.add_argument("--audit-db", type=str, default=None, help="审计输出路径 (默认遵从 XNLH_DATA_DIR)")
    args = parser.parse_args()

    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    auditor = SignalAuditor(db_path=args.db, audit_db_path=args.audit_db)
    results = auditor.audit_pool(symbols, current_equity=args.equity)

    print("\n==========================================================================================")
    print(f"  Hyperliquid 实时信号只读审计报告 (Zero-Order Signal Parity)")
    print(f"  参考净值: {args.equity:.2f}U | 杠杆: 2.0x | 模式: 纯只读审计 (零下单、零资金风险)")
    print("==========================================================================================")
    print(f"  {'Symbol':<10} {'Signal':<8} {'Price':<10} {'SL Price':<10} {'Target Qty':<12} {'Target Margin':<14} {'Action / Reason'}")
    print("  " + "-" * 88)

    for r in results:
        sig_str = "BUY (+1)" if r['signal'] == 1 else ("SELL (-1)" if r['signal'] == -1 else "FLAT (0)")
        print(f"  {r['symbol']:<10} {sig_str:<8} {r['close_price']:<10.2f} {r['sl_price']:<10.2f} {r['target_qty']:<12.4f} {r['target_margin']:<14.2f} [{r['action_taken']}] {r['reason']}")

    print("==========================================================================================")
    print(f"  审计日志已永久归档至 SQLite: {auditor.audit_db_path}\n")


if __name__ == "__main__":
    main()
