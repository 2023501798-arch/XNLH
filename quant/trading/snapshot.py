"""
Data Snapshot System
====================
Freeze all relevant data when a signal is generated.
Prevents recalculation issues and enables replay.
"""
import sqlite3
import json
from datetime import datetime, timezone
from typing import Dict, Any, Optional


from trading.db import get_connection

class DataSnapshot:
    """Freeze data at signal generation time."""

    def __init__(self, db_path: str = None):
        self.db_name = "trading_log.db"
        self._init_db()

    def _init_db(self):
        """Initialize snapshot table."""
        with get_connection(self.db_name) as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS data_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trade_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                snapshot_type TEXT NOT NULL,
                data TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )''')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_snapshot_trade_id ON data_snapshots(trade_id)')

    def save_signal_snapshot(self, trade_id: str, symbol: str,
                             oi_value: float, oi_chg: float,
                             funding_rate: float, price: float,
                             percentile: float, weight: float,
                             confidence: float, health_score: float,
                             ic_values: Dict[str, float] = None):
        """Save complete snapshot when signal is generated."""
        snapshot = {
            'symbol': symbol,
            'oi_value': oi_value,
            'oi_chg': oi_chg,
            'funding_rate': funding_rate,
            'price': price,
            'percentile': percentile,
            'weight': weight,
            'confidence': confidence,
            'health_score': health_score,
            'ic_values': ic_values or {},
            'timestamp': datetime.now(timezone.utc).isoformat(),
        }

        with get_connection(self.db_name) as conn:
            conn.execute(
                'INSERT INTO data_snapshots (trade_id, timestamp, snapshot_type, data) VALUES (?, ?, ?, ?)',
                (trade_id, datetime.now(timezone.utc).isoformat(), 'signal', json.dumps(snapshot))
            )

    def save_position_snapshot(self, trade_id: str, symbol: str,
                               direction: str, entry_price: float,
                               quantity: float, stop_loss: float,
                               take_profit: float, trailing_sl: float,
                               max_hold_hours: int):
        """Save position state snapshot."""
        snapshot = {
            'symbol': symbol,
            'direction': direction,
            'entry_price': entry_price,
            'quantity': quantity,
            'stop_loss': stop_loss,
            'take_profit': take_profit,
            'trailing_sl': trailing_sl,
            'max_hold_hours': max_hold_hours,
            'timestamp': datetime.now(timezone.utc).isoformat(),
        }

        with get_connection(self.db_name) as conn:
            conn.execute(
                'INSERT INTO data_snapshots (trade_id, timestamp, snapshot_type, data) VALUES (?, ?, ?, ?)',
                (trade_id, datetime.now(timezone.utc).isoformat(), 'position', json.dumps(snapshot))
            )

    def save_exit_snapshot(self, trade_id: str, symbol: str,
                           exit_price: float, exit_type: str,
                           pnl: float, pnl_pct: float,
                           hold_hours: float):
        """Save exit snapshot."""
        snapshot = {
            'symbol': symbol,
            'exit_price': exit_price,
            'exit_type': exit_type,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'hold_hours': hold_hours,
            'timestamp': datetime.now(timezone.utc).isoformat(),
        }

        with get_connection(self.db_name) as conn:
            conn.execute(
                'INSERT INTO data_snapshots (trade_id, timestamp, snapshot_type, data) VALUES (?, ?, ?, ?)',
                (trade_id, datetime.now(timezone.utc).isoformat(), 'exit', json.dumps(snapshot))
            )

    def get_snapshot(self, trade_id: str, snapshot_type: str = None) -> Optional[Dict]:
        """Get snapshot for a trade."""
        with get_connection(self.db_name) as conn:
            conn.row_factory = sqlite3.Row

            if snapshot_type:
                row = conn.execute(
                    'SELECT * FROM data_snapshots WHERE trade_id = ? AND snapshot_type = ? ORDER BY timestamp DESC LIMIT 1',
                    (trade_id, snapshot_type)
                ).fetchone()
            else:
                row = conn.execute(
                    'SELECT * FROM data_snapshots WHERE trade_id = ? ORDER BY timestamp DESC LIMIT 1',
                    (trade_id,)
                ).fetchone()

        if row:
            result = dict(row)
            result['data'] = json.loads(result['data'])
            return result
        return None

    def get_all_snapshots(self, trade_id: str) -> list:
        """Get all snapshots for a trade."""
        with get_connection(self.db_name) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                'SELECT * FROM data_snapshots WHERE trade_id = ? ORDER BY timestamp',
                (trade_id,)
            ).fetchall()

        results = []
        for row in rows:
            result = dict(row)
            result['data'] = json.loads(result['data'])
            results.append(result)
        return results


# Global instance
snapshot = DataSnapshot()
