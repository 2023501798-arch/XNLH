"""
Strategy Configuration Versioning
==================================
Track all parameter changes with timestamps.

标的配置集中管理 — 换标的只改 SYMBOL_CONFIG 一个地方。
"""
import json
import sqlite3
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from dataclasses import dataclass, field


# ===== 标的配置 (唯一事实源 — 换标的只改这里) =====
SYMBOL_CONFIG = {
    'HYPE': {
        'weight': 1/3,
        'step_size': 0.01,
        'min_qty': 0.01,
        'min_cost': 5,
        'price_precision': 4,   # 止损/止盈价格小数位
    },
    'ZEC': {
        'weight': 1/3,
        'step_size': 0.001,
        'min_qty': 0.001,
        'min_cost': 5,
        'price_precision': 2,
    },
    'ETH': {
        'weight': 1/3,
        'step_size': 0.001,
        'min_qty': 0.001,
        'min_cost': 5,
        'price_precision': 2,
    },
}

# 派生变量
UNIVERSE = list(SYMBOL_CONFIG.keys())
WEIGHTS = {sym: cfg['weight'] for sym, cfg in SYMBOL_CONFIG.items()}

def get_step_size(symbol):
    return SYMBOL_CONFIG.get(symbol, {}).get('step_size', 0.001)

def get_min_qty(symbol):
    return SYMBOL_CONFIG.get(symbol, {}).get('min_qty', 0.001)

def get_min_cost(symbol):
    return SYMBOL_CONFIG.get(symbol, {}).get('min_cost', 5)

def get_price_precision(symbol):
    return SYMBOL_CONFIG.get(symbol, {}).get('price_precision', 4)


@dataclass
class StrategyVersion:
    """Strategy configuration version."""
    version: str
    factor: str
    factor_params: Dict[str, Any]
    risk_params: Dict[str, Any]
    allocation_params: Dict[str, Any]
    universe: list
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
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
        'weights': WEIGHTS,
        'sweep_last_position': True,  # 最后一仓自动倾斜扫尾全部剩余可用保证金
    },
    universe=UNIVERSE,
    notes='oiv_chg_6h factor, 6h timeframe, validated 2026-07-21',
)


from trading.db import get_connection

class StrategyConfigManager:
    """Manage strategy configuration versions."""

    def __init__(self, db_path: str = None):
        self.db_name = 'trading_log.db'
        self._initialized = False

    def _ensure_init(self):
        """P3-1: 延迟初始化，避免 import 时执行数据库写操作。"""
        if not self._initialized:
            self._init_db()
            self._ensure_current_version()
            self._initialized = True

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
        """Ensure current version exists in database and is up-to-date."""
        import hashlib
        # P2-3 修复: MD5 排除 created_at (每次启动 default_factory 都不同, 导致恒误报)
        config_dict = CURRENT_VERSION.to_dict()
        config_dict_for_hash = {k: v for k, v in config_dict.items() if k != 'created_at'}
        current_config_json = json.dumps(config_dict_for_hash, sort_keys=True)
        current_config_hash = hashlib.md5(current_config_json.encode()).hexdigest()

        with get_connection(self.db_name) as conn:
            existing = conn.execute(
                'SELECT version, config FROM strategy_config WHERE version = ?',
                (CURRENT_VERSION.version,)
            ).fetchone()

            if not existing:
                # New version — insert (store full dict including created_at)
                conn.execute(
                    'INSERT INTO strategy_config (version, config, is_active) VALUES (?, ?, 1)',
                    (CURRENT_VERSION.version, json.dumps(CURRENT_VERSION.to_dict(), sort_keys=True))
                )
            else:
                # P1-5: 检查配置内容是否变化 (版本号相同但参数不同时更新)
                # P2-3: 对比时也排除 created_at
                try:
                    existing_dict = json.loads(existing[1])
                    existing_dict_for_hash = {k: v for k, v in existing_dict.items() if k != 'created_at'}
                    existing_hash = hashlib.md5(json.dumps(existing_dict_for_hash, sort_keys=True).encode()).hexdigest()
                except (json.JSONDecodeError, TypeError):
                    existing_hash = ''
                if existing_hash != current_config_hash:
                    conn.execute(
                        'UPDATE strategy_config SET config=? WHERE version=?',
                        (json.dumps(CURRENT_VERSION.to_dict(), sort_keys=True), CURRENT_VERSION.version)
                    )
                    print(f"  [StrategyConfig] Updated config for version {CURRENT_VERSION.version} (content changed)")

    def get_active_config(self) -> Optional[StrategyVersion]:
        """Get currently active strategy configuration."""
        self._ensure_init()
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
        self._ensure_init()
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


# Global instance — P3-1: 使用懒加载代理避免 import 副作用
class _LazyConfigManager:
    """Proxy that initializes StrategyConfigManager on first access."""
    def __init__(self):
        self._instance = None
    def _get(self):
        if self._instance is None:
            self._instance = StrategyConfigManager()
        return self._instance
    def __getattr__(self, name):
        return getattr(self._get(), name)

config_manager = _LazyConfigManager()
