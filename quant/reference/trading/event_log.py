"""
Event Log System
================
Structured event logging for trading system.
All events are logged to SQLite for replay and analysis.
"""
import sqlite3
import json
from datetime import datetime, timezone
from typing import Optional, Dict, Any
from enum import Enum


class EventType(Enum):
    # Signal events
    SIGNAL_GENERATED = "signal_generated"
    SIGNAL_APPROVED = "signal_approved"
    SIGNAL_REJECTED = "signal_rejected"

    # Order events
    ORDER_SUBMITTED = "order_submitted"
    ORDER_ACCEPTED = "order_accepted"
    ORDER_FILLED = "order_filled"
    ORDER_CANCELLED = "order_cancelled"
    ORDER_REJECTED = "order_rejected"

    # Position events
    POSITION_OPENED = "position_opened"
    POSITION_CLOSED = "position_closed"
    POSITION_UPDATED = "position_updated"

    # Exit events
    STOP_LOSS_TRIGGERED = "stop_loss_triggered"
    TAKE_PROFIT_TRIGGERED = "take_profit_triggered"
    TRAILING_SL_TRIGGERED = "trailing_sl_triggered"
    TIMEOUT_TRIGGERED = "timeout_triggered"
    SIGNAL_EXIT_TRIGGERED = "signal_exit_triggered"

    # System events
    ENGINE_STARTED = "engine_started"
    ENGINE_STOPPED = "engine_stopped"
    HEALTH_CHECK = "health_check"
    HEALTH_DEGRADED = "health_degraded"
    IC_UPDATED = "ic_updated"
    CAPITAL_UPDATED = "capital_updated"
    LEVERAGE_SET = "leverage_set"

    # Error events
    API_FAILED = "api_failed"
    ORDER_FAILED = "order_failed"
    CIRCUIT_BREAKER = "circuit_breaker"


from trading.db import get_connection

class EventLog:
    """Structured event logger for trading system."""

    def __init__(self, db_path: str = None):
        self.db_name = "trading_log.db"
        self._init_db()

    def _init_db(self):
        """Initialize event log table."""
        with get_connection(self.db_name) as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS event_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                event_type TEXT NOT NULL,
                trade_id TEXT,
                symbol TEXT,
                data TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )''')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_event_trade_id ON event_log(trade_id)')

    def log_batch(self, events: list):
        """批量写入事件，保证原子性。

        Args:
            events: list of (event_type, trade_id, symbol, data) tuples
        """
        with get_connection(self.db_name) as conn:
            for event_type, trade_id, symbol, data in events:
                conn.execute(
                    'INSERT INTO event_log (timestamp, event_type, trade_id, symbol, data) VALUES (?, ?, ?, ?, ?)',
                    (
                        datetime.now(timezone.utc).isoformat(),
                        event_type.value if hasattr(event_type, 'value') else event_type,
                        trade_id,
                        symbol,
                        json.dumps(data) if data else None,
                    )
                )
            conn.execute('CREATE INDEX IF NOT EXISTS idx_event_type ON event_log(event_type)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_event_timestamp ON event_log(timestamp)')

    def log(self, event_type: EventType, trade_id: str = None,
            symbol: str = None, data: Dict[str, Any] = None):
        """Log an event."""
        with get_connection(self.db_name) as conn:
            conn.execute(
                'INSERT INTO event_log (timestamp, event_type, trade_id, symbol, data) VALUES (?, ?, ?, ?, ?)',
                (
                    datetime.now(timezone.utc).isoformat(),
                    event_type.value,
                    trade_id,
                    symbol,
                    json.dumps(data) if data else None,
                )
            )

    # Signal events
    def signal_generated(self, trade_id: str, symbol: str, direction: str,
                         score: float, confidence: float, reason: str):
        self.log(EventType.SIGNAL_GENERATED, trade_id, symbol, {
            'direction': direction,
            'score': score,
            'confidence': confidence,
            'reason': reason,
        })

    def signal_approved(self, trade_id: str, symbol: str, weight: float):
        self.log(EventType.SIGNAL_APPROVED, trade_id, symbol, {
            'weight': weight,
        })

    def signal_rejected(self, trade_id: str, symbol: str, reason: str):
        self.log(EventType.SIGNAL_REJECTED, trade_id, symbol, {
            'reason': reason,
        })

    # Order events
    def order_submitted(self, trade_id: str, symbol: str, order_id: str,
                        direction: str, quantity: float, price: float = None):
        self.log(EventType.ORDER_SUBMITTED, trade_id, symbol, {
            'order_id': order_id,
            'direction': direction,
            'quantity': quantity,
            'price': price,
        })

    def order_filled(self, trade_id: str, symbol: str, order_id: str,
                     filled_price: float, filled_quantity: float, fee: float):
        self.log(EventType.ORDER_FILLED, trade_id, symbol, {
            'order_id': order_id,
            'filled_price': filled_price,
            'filled_quantity': filled_quantity,
            'fee': fee,
        })

    def order_failed(self, trade_id: str, symbol: str, reason: str):
        self.log(EventType.ORDER_FAILED, trade_id, symbol, {
            'reason': reason,
        })

    # Position events
    def position_opened(self, trade_id: str, symbol: str, direction: str,
                        entry_price: float, quantity: float):
        self.log(EventType.POSITION_OPENED, trade_id, symbol, {
            'direction': direction,
            'entry_price': entry_price,
            'quantity': quantity,
        })

    def position_closed(self, trade_id: str, symbol: str, exit_price: float,
                        pnl: float, pnl_pct: float, exit_type: str):
        self.log(EventType.POSITION_CLOSED, trade_id, symbol, {
            'exit_price': exit_price,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'exit_type': exit_type,
        })

    # Exit events
    def stop_loss_triggered(self, trade_id: str, symbol: str, price: float, pnl_pct: float):
        self.log(EventType.STOP_LOSS_TRIGGERED, trade_id, symbol, {
            'price': price,
            'pnl_pct': pnl_pct,
        })

    def take_profit_triggered(self, trade_id: str, symbol: str, price: float, pnl_pct: float):
        self.log(EventType.TAKE_PROFIT_TRIGGERED, trade_id, symbol, {
            'price': price,
            'pnl_pct': pnl_pct,
        })

    def trailing_sl_triggered(self, trade_id: str, symbol: str, price: float, pnl_pct: float):
        self.log(EventType.TRAILING_SL_TRIGGERED, trade_id, symbol, {
            'price': price,
            'pnl_pct': pnl_pct,
        })

    # System events
    def engine_started(self, mode: str, capital: float, symbols: list):
        self.log(EventType.ENGINE_STARTED, data={
            'mode': mode,
            'capital': capital,
            'symbols': symbols,
        })

    def capital_updated(self, new_capital: float, old_capital: float):
        self.log(EventType.CAPITAL_UPDATED, data={
            'new_capital': new_capital,
            'old_capital': old_capital,
        })

    def health_check(self, score: float, details: dict):
        self.log(EventType.HEALTH_CHECK, data={
            'score': score,
            'details': details,
        })

    def circuit_breaker(self, reason: str):
        self.log(EventType.CIRCUIT_BREAKER, data={
            'reason': reason,
        })

    # Query methods
    def get_events_by_trade_id(self, trade_id: str) -> list:
        """Get all events for a specific trade."""
        with get_connection(self.db_name) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                'SELECT * FROM event_log WHERE trade_id = ? ORDER BY timestamp',
                (trade_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    def get_events_by_type(self, event_type: EventType, limit: int = 100) -> list:
        """Get events by type."""
        with get_connection(self.db_name) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                'SELECT * FROM event_log WHERE event_type = ? ORDER BY timestamp DESC LIMIT ?',
                (event_type.value, limit)
            ).fetchall()
        return [dict(r) for r in rows]

    def get_recent_events(self, limit: int = 50) -> list:
        """Get recent events."""
        with get_connection(self.db_name) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                'SELECT * FROM event_log ORDER BY timestamp DESC LIMIT ?',
                (limit,)
            ).fetchall()
        return [dict(r) for r in rows]


# Global instance
event_log = EventLog()
