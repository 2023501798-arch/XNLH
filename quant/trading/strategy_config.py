"""
Strategy Configuration Versioning
==================================
Track all parameter changes with timestamps.
"""
import json
import sqlite3
from datetime import datetime
from typing import Dict, Any, Optional
from dataclasses import dataclass, field


@dataclass
class StrategyVersion:
    """Strategy configuration version."""
    version: str
    factor: str
    factor_params: Dict[str, Any]
    risk_params: Dict[str, Any]
    allocation_params: Dict[str, Any]
    universe: list
    created_at: datetime = field(default_factory=datetime.now)
    notes: str = ''

    def to_dict(self) -> dict:
        return {
            'version': self.version,
            'factor': self.factor,
            'factor_params': self.factor_params,
            'risk_params': self.risk_params,
            'allocation_params': self.allocation_params,
            'universe': self.universe,
            'created_at': self.created_at.isoformat(),
            'notes': self.notes,
        }


# Current strategy version
CURRENT_VERSION = StrategyVersion(
    version='v1.1',
    factor='oiv_chg_6h',
    factor_params={
        'lookback': 24,
        'threshold': 20,
        'formula': '(OI_value[t] - OI_value[t-6h]) / OI_value[t-6h]',
        'timeframe': '6h',
    },
    risk_params={
        'fixed_sl': 0.05,
        'trailing_sl': 0.04,
        'take_profit': 0.05,
        'max_hold_hours': 24,
        'max_positions': 3,
    },
    allocation_params={
        'mode': 'sweep_remaining_free_margin',
        'weights': {
            'BTC': 0.30,
            'HYPE': 0.334,
            'ZEC': 0.366,
        },
        'sweep_last_position': True,  # 最后一仓自动倾斜扫尾全部剩余可用保证金
    },
    universe=['BTC', 'HYPE', 'ZEC'],
    notes='oiv_chg_6h factor, 6h timeframe, validated 2026-07-21',
)


from trading.db import get_connection

class StrategyConfigManager:
    """Manage strategy configuration versions."""

    def __init__(self, db_path: str = None):
        self.db_name = 'trading_log.db'
        self._init_db()
        self._ensure_current_version()

    def _init_db(self):
        """Initialize strategy config table."""
        with get_connection(self.db_name) as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS strategy_config (
                version TEXT PRIMARY KEY,
                config TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                is_active INTEGER DEFAULT 0
            )''')

    def _ensure_current_version(self):
        """Ensure current version exists in database."""
        with get_connection(self.db_name) as conn:
            existing = conn.execute(
                'SELECT version FROM strategy_config WHERE version = ?',
                (CURRENT_VERSION.version,)
            ).fetchone()

            if not existing:
                conn.execute(
                    'INSERT INTO strategy_config (version, config, is_active) VALUES (?, ?, 1)',
                    (CURRENT_VERSION.version, json.dumps(CURRENT_VERSION.to_dict()))
                )

    def get_active_config(self) -> Optional[StrategyVersion]:
        """Get currently active strategy configuration."""
        with get_connection(self.db_name) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                'SELECT * FROM strategy_config WHERE is_active = 1 ORDER BY created_at DESC LIMIT 1'
            ).fetchone()

        if row:
            config = json.loads(row['config'])
            if 'created_at' in config and isinstance(config['created_at'], str):
                config['created_at'] = datetime.fromisoformat(config['created_at'])
            return StrategyVersion(**config)
        return CURRENT_VERSION

    def get_config_by_version(self, version: str) -> Optional[StrategyVersion]:
        """Get strategy configuration by version."""
        with get_connection(self.db_name) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                'SELECT * FROM strategy_config WHERE version = ?',
                (version,)
            ).fetchone()

        if row:
            config = json.loads(row['config'])
            if 'created_at' in config and isinstance(config['created_at'], str):
                config['created_at'] = datetime.fromisoformat(config['created_at'])
            return StrategyVersion(**config)
        return None

    def add_version(self, version: StrategyVersion):
        """Add a new strategy version."""
        with get_connection(self.db_name) as conn:
            conn.execute('UPDATE strategy_config SET is_active = 0')
            conn.execute(
                'INSERT INTO strategy_config (version, config, is_active) VALUES (?, ?, 1)',
                (version.version, json.dumps(version.to_dict()))
            )

    def get_all_versions(self) -> list:
        """Get all strategy versions."""
        with get_connection(self.db_name) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                'SELECT * FROM strategy_config ORDER BY created_at DESC'
            ).fetchall()

        results = []
        for row in rows:
            config = json.loads(row['config'])
            if 'created_at' in config and isinstance(config['created_at'], str):
                config['created_at'] = datetime.fromisoformat(config['created_at'])
            results.append(StrategyVersion(**config))
        return results


# Global instance
config_manager = StrategyConfigManager()
