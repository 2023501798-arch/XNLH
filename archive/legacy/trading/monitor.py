"""
Monitor — Records everything for replay and analysis.
======================================================
Logs: Signal → Order → Fill → Position → PnL
Every decision is traceable.
"""
import sqlite3
import json
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from trading.models import (
    AlphaSignal, TradeIntent, Order, TradeRecord,
    AlphaHealth, Position
)


class Monitor:
    """
    Monitor v1 — Records all trading activity.
    """

    def __init__(self, db_path=None):
        if db_path is None:
            # 2026-08-23 审计修复: 自拼路径在无 env 的 Linux 进程会落到
            # quant/data/ 歪库 (decision_log 静默写歪) — 统一委托 get_db_path
            from trading.db import get_db_path
            db_path = get_db_path('trading_log.db')
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        """Initialize logging database."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS decision_log (
                    ts TEXT PRIMARY KEY,
                    alpha TEXT, score REAL, weight REAL,
                    regime TEXT, risk TEXT, portfolio TEXT,
                    reason TEXT, confidence REAL,
                    mode TEXT
                )
            ''')

            conn.execute('''
                CREATE TABLE IF NOT EXISTS signals (
                    ts TEXT, symbol TEXT, direction TEXT,
                    score REAL, confidence REAL, reason TEXT,
                    alpha_name TEXT, status TEXT DEFAULT 'SIGNAL'
                )
            ''')
            # 向后兼容：为旧表添加 status 列
            try:
                conn.execute("ALTER TABLE signals ADD COLUMN status TEXT DEFAULT 'SIGNAL'")
            except Exception:
                pass  # 列已存在

            conn.execute('''
                CREATE TABLE IF NOT EXISTS intents (
                    ts TEXT, symbol TEXT, direction TEXT,
                    weight REAL, score REAL, confidence REAL,
                    alpha_name TEXT, stop_loss REAL, take_profit REAL,
                    reason TEXT, risk_notes TEXT
                )
            ''')

            conn.execute('''
                CREATE TABLE IF NOT EXISTS orders (
                    ts TEXT, order_id TEXT, symbol TEXT,
                    direction TEXT, order_type TEXT,
                    quantity REAL, price REAL,
                    status TEXT, exchange_order_id TEXT,
                    filled_price REAL, filled_quantity REAL, fee REAL
                )
            ''')

            conn.execute('''
                CREATE TABLE IF NOT EXISTS trades (
                    ts TEXT, trade_id TEXT, symbol TEXT,
                    direction TEXT, alpha_name TEXT,
                    entry_price REAL, exit_price REAL,
                    entry_time TEXT, exit_time TEXT,
                    exit_type TEXT, pnl REAL, pnl_pct REAL,
                    fee_total REAL, score REAL, confidence REAL,
                    reason TEXT, signal_period TEXT, funding_paid REAL DEFAULT 0, signal_open_price REAL DEFAULT 0
                )
            ''')

            conn.execute('''
                CREATE TABLE IF NOT EXISTS equity (
                    ts TEXT PRIMARY KEY, equity REAL,
                    capital REAL, positions INTEGER
                )
            ''')

            conn.execute('''
                CREATE TABLE IF NOT EXISTS alpha_health (
                    ts TEXT, alpha_name TEXT,
                    rolling_ic REAL, rolling_win_rate REAL,
                    rolling_sharpe REAL, is_healthy INTEGER
                )
            ''')

            conn.commit()
        finally:
            conn.close()

    def log_decision(self, alpha, score, weight, regime, risk, portfolio, reason, confidence, mode='shadow'):
        """Log a trading decision — the most important log."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute('''
                INSERT INTO decision_log VALUES (?,?,?,?,?,?,?,?,?,?)
            ''', (
                datetime.now(timezone.utc).isoformat(),
                alpha, score, weight,
                regime, risk, portfolio,
                reason, confidence, mode,
            ))
            conn.commit()
        finally:
            conn.close()

    def log_signal(self, signal: AlphaSignal, status: str = 'SIGNAL'):
        """Log an alpha signal with execution status.

        Status values:
        - SIGNAL: Raw signal (deprecated, kept for backward compat)
        - EXECUTED: Signal led to a new position order
        - BLOCKED: Signal blocked by 6H dedup
        - REVERSAL: Signal caused a reversal (close old + open new)
        - HOLDING: Already holding same direction, no action needed
        - FLAT: No signal (standby)
        """
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute('''
                INSERT INTO signals VALUES (?,?,?,?,?,?,?,?)
            ''', (
                signal.timestamp.isoformat(),
                signal.symbol,
                signal.direction.name,
                signal.score,
                signal.confidence,
                signal.reason,
                signal.alpha_name,
                status,
            ))
            conn.commit()
        finally:
            conn.close()

    def log_intent(self, intent: TradeIntent):
        """Log a trade intent."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute('''
                INSERT INTO intents VALUES (?,?,?,?,?,?,?,?,?,?,?)
            ''', (
                intent.timestamp.isoformat(),
                intent.symbol,
                intent.direction.name,
                intent.weight,
                intent.score,
                intent.confidence,
                intent.alpha_name,
                intent.stop_loss,
                intent.take_profit,
                intent.reason,
                intent.risk_notes,
            ))
            conn.commit()
        finally:
            conn.close()

    def log_order(self, order: Order):
        """Log an order."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute('''
                INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            ''', (
                order.created_at.isoformat(),
                order.id,
                order.symbol,
                order.direction.name,
                order.order_type.value,
                order.quantity,
                order.price,
                order.status.value,
                order.exchange_order_id,
                order.filled_price,
                order.filled_quantity,
                order.fee,
            ))
            conn.commit()
        finally:
            conn.close()

    def log_trade(self, trade: TradeRecord) -> bool:
        """Persist a completed trade once per lifecycle, independently of events.

        Return False for an already-closed trade so callers do not count its
        loss twice. BEGIN IMMEDIATE serializes the check and insert without
        adding a unique index that could fail on historical duplicate rows.
        """
        # 计算signal_period：日桶 (dual_mode_1h 每日每标的一笔)
        from datetime import timezone
        # P1-4: 安全处理 entry_time — 可能是 str 或 datetime
        if isinstance(trade.entry_time, str):
            try:
                entry_dt = datetime.fromisoformat(trade.entry_time.replace(' ', 'T'))
            except Exception:
                entry_dt = datetime.now(timezone.utc)
        else:
            entry_dt = trade.entry_time
        if entry_dt.tzinfo is None:
            entry_dt = entry_dt.replace(tzinfo=timezone.utc)
        # P1 (2026-08-16): 归一化回 trade 对象 — 下方 INSERT 的 entry_time.isoformat()
        # 只接受 datetime, str 输入会 AttributeError 使整笔平仓记录丢失
        trade.entry_time = entry_dt
        # 转换为UTC
        entry_utc = entry_dt.astimezone(timezone.utc)
        signal_period = f"{entry_utc.strftime('%Y-%m-%d')}-d"

        trade_id = getattr(trade, 'trade_id', None) or trade.id
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        try:
            conn.execute('BEGIN IMMEDIATE')
            existing = conn.execute(
                'SELECT 1 FROM trades WHERE trade_id=? AND symbol=? '
                'AND exit_time IS NOT NULL AND pnl IS NOT NULL LIMIT 1',
                (trade_id, trade.symbol)).fetchone()
            if existing:
                return False
            # Replace an unfinished recovery row, not a second lifecycle.
            conn.execute('DELETE FROM trades WHERE trade_id=? AND symbol=? '
                         'AND (exit_time IS NULL OR pnl IS NULL)', (trade_id, trade.symbol))
            conn.execute('''
                INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ''', (
                datetime.now(timezone.utc).isoformat(),
                # P1 (2026-08-16): 优先写引擎设置的 trade_id (与 event_log 对齐,
                # 审计链可 join); 旧版写 trade.id (随机 uuid) 导致两表 trade_id 永不匹配
                getattr(trade, 'trade_id', None) or trade.id,
                trade.symbol,
                trade.direction.name,
                trade.alpha_name,
                trade.entry_price,
                trade.exit_price,
                trade.entry_time.isoformat(),
                trade.exit_time.isoformat(),
                trade.exit_type.value,
                trade.pnl,
                trade.pnl_pct,
                trade.fee_total,
                trade.score,
                trade.confidence,
                trade.reason,
                signal_period,
                getattr(trade, 'funding_paid', 0.0),
                getattr(trade, 'signal_open_price', 0.0),
            ))
            conn.commit()
            return True
        finally:
            conn.close()

    def log_equity(self, equity: float, capital: float, positions: int):
        """Log equity snapshot."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute('''
                INSERT OR REPLACE INTO equity VALUES (?,?,?,?)
            ''', (datetime.now(timezone.utc).isoformat(), equity, capital, positions))
            conn.commit()
        finally:
            conn.close()

    def log_alpha_health(self, health: AlphaHealth):
        """Log alpha health metrics."""
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute('''
                INSERT INTO alpha_health VALUES (?,?,?,?,?,?)
            ''', (
                datetime.now(timezone.utc).isoformat(),
                health.alpha_name,
                health.rolling_ic,
                health.rolling_win_rate,
                health.rolling_sharpe,
                1 if health.is_healthy else 0,
            ))
            conn.commit()
        finally:
            conn.close()

    def get_recent_signals(self, hours: int = 24) -> List[dict]:
        """Get recent signals."""
        conn = sqlite3.connect(self.db_path)
        try:
            cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
            rows = conn.execute(
                'SELECT * FROM signals WHERE ts > ? ORDER BY ts DESC', (cutoff,)
            ).fetchall()
            return rows
        finally:
            conn.close()

    def get_recent_trades(self, days: int = 7) -> List[dict]:
        """Get recent trades."""
        conn = sqlite3.connect(self.db_path)
        try:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
            rows = conn.execute(
                'SELECT * FROM trades WHERE ts > ? ORDER BY ts DESC', (cutoff,)
            ).fetchall()
            return rows
        finally:
            conn.close()

    def get_equity_curve(self, days: int = 30) -> List[dict]:
        """Get equity curve."""
        conn = sqlite3.connect(self.db_path)
        try:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
            rows = conn.execute(
                'SELECT * FROM equity WHERE ts > ? ORDER BY ts', (cutoff,)
            ).fetchall()
            return rows
        finally:
            conn.close()

    def replay_day(self, date: str) -> dict:
        """
        Replay a specific day's activity.

        Args:
            date: Date string (YYYY-MM-DD)

        Returns: dict with all activity for that day
        """
        conn = sqlite3.connect(self.db_path)
        try:
            signals = conn.execute(
                "SELECT * FROM signals WHERE ts LIKE ? ORDER BY ts", (f'{date}%',)
            ).fetchall()

            intents = conn.execute(
                "SELECT * FROM intents WHERE ts LIKE ? ORDER BY ts", (f'{date}%',)
            ).fetchall()

            orders = conn.execute(
                "SELECT * FROM orders WHERE ts LIKE ? ORDER BY ts", (f'{date}%',)
            ).fetchall()

            trades = conn.execute(
                "SELECT * FROM trades WHERE ts LIKE ? OR exit_time LIKE ? ORDER BY ts",
                (f'{date}%', f'{date}%')
            ).fetchall()

            equity = conn.execute(
                "SELECT * FROM equity WHERE ts LIKE ? ORDER BY ts", (f'{date}%',)
            ).fetchall()

            return {
                'date': date,
                'signals': signals,
                'intents': intents,
                'orders': orders,
                'trades': trades,
                'equity': equity,
            }
        finally:
            conn.close()
