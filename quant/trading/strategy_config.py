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
# 2026-08-16 与币安交易所过滤器实测对齐 (fapiPublicGetExchangeInfo):
#   SNDKUSDT/SPCXUSDT 均为 stepSize=0.01, minQty=0.01, minNotional=5, tickSize=0.01
SYMBOL_CONFIG = {
    'SNDK': {
        'weight': 0.75,       # 主仓 (干净窗口 PF 4.15 / WR 68%)
        'step_size': 0.01,
        'min_qty': 0.01,
        'min_cost': 5,
        'price_precision': 2,   # tickSize=0.01 — 4位小数会被交易所拒收
    },
    'SPCX': {
        'weight': 0.25,       # 次仓
        'step_size': 0.01,    # 实测 0.01 (曾误配 0.001, 下单必拒)
        'min_qty': 0.01,      # 实测 0.01 (曾误配 0.001)
        'min_cost': 5,
        'price_precision': 2,   # tickSize=0.01
    },
}

# 派生变量
UNIVERSE = list(SYMBOL_CONFIG.keys())
WEIGHTS = {sym: cfg['weight'] for sym, cfg in SYMBOL_CONFIG.items()}

# 杠杆 (冻结参数: 所有标的固定 2.0x; weight 语义 = 保证金预算占比)
LEVERAGE = 2.0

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
    version='v2.0',
    factor='dual_mode_1h',
    factor_params={
        'hold_hours': 3,
        'wick_threshold': 0.38,
        'body_threshold': 0.55,
        'timeframe': '1h',
        'session': '13:00-20:00 UTC (美股开盘), 入场窗 14-16 点',
    },
    risk_params={
        'fixed_sl': 0.03,          # 硬止损 3% (动态SL=极值±0.3% 优先)
        'trailing_sl': 0.015,      # 移动止损 1.5%
        'take_profit': 0.15,       # 硬止盈 15% (2026-08-15 用户指令; 交易所TP单+引擎兜底双执行, 日常出场仍靠 trailing)
        'max_hold_hours': 3,       # 冻结约束: 持仓最长 3 小时 (20:00 UTC EOD 硬平仓由引擎独立执行)
        'max_positions': 2,
    },
    allocation_params={
        'mode': 'fixed_weights',
        'weights': WEIGHTS,
    },
    universe=UNIVERSE,
    notes='dual_mode_1h, 冻结参数 2026-08-15 (108组扫描平原中心)',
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
                # P2-8: 插入前清除所有旧 active, 保证任意时刻只有一个 active 版本
                conn.execute('UPDATE strategy_config SET is_active = 0')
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
                # P2-8: 无论走哪个分支, 收口时强制"仅当前版本 active"
                conn.execute(
                    'UPDATE strategy_config SET is_active = CASE WHEN version = ? THEN 1 ELSE 0 END',
                    (CURRENT_VERSION.version,)
                )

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
