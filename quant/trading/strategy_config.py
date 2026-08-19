"""
Strategy Configuration Versioning — v3.0 统一版
==================================
Track all parameter changes with timestamps.

v3.0 (5D_Macro_Sector_Swing): 5D 美股宏观行业轮动波段系统
  - 每日盘前零前视选股 → Top 5 标的动态轮动 (激进阶梯满仓)
  - 防接盘执行器 (Anti-Trap Gap Filter)
  - 激进阶梯仓位 (40/30/20/5/5 = 100% 满仓)
  - 3.5% 移动止损 + 5.0% 硬止损 + 5D 时间退出
  - MAE/MFE 全生命周期影子跟踪
  - 1.0x 纯现货无杠杆

标的列表来源: expanded_100_taxonomy.json (96 个标的, 7 个行业)
UNIVERSE 从 taxonomy 动态生成, 不再硬编码。
SYMBOL_CONFIG 只存交易所下单参数, 所有标的共享默认值。
"""
import json
import sqlite3
import os
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from dataclasses import dataclass, field


# ===== 标的配置 =====
# v3.0: UNIVERSE 从 expanded_100_taxonomy.json 动态生成 (唯一事实源)
# SYMBOL_CONFIG 只存交易所下单参数, 所有标的共享币安美股代币的统一默认值
# (2026-08-16 实测: SNDKUSDT/SPCXUSDT 均为 stepSize=0.01, minQty=0.01, minNotional=5)

# 默认交易所参数 — 币安美股代币化产品的统一过滤器
_DEFAULT_EXCHANGE_PARAMS = {
    'step_size': 0.01,
    'min_qty': 0.01,
    'min_cost': 5,
    'price_precision': 2,
}

# 已知有特殊参数的标的 (其余全部用默认值)
_SYMBOL_OVERRIDES = {
    # 如有特殊标的在此添加
}

def _load_universe_from_taxonomy():
    """从 expanded_100_taxonomy.json 读取币安可交易标的列表 (binance_tradable=true)"""
    taxonomy_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        'data', 'expanded_100_taxonomy.json'
    )
    try:
        with open(taxonomy_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        symbols = []
        for sec_data in data.get('sectors', {}).values():
            for t in sec_data.get('tickers', []):
                if isinstance(t, dict):
                    if t.get('binance_tradable', False):
                        ticker = t.get('ticker', '')
                        if ticker and ticker not in symbols:
                            symbols.append(ticker)
                # 旧格式兼容: symbols 数组
            for sym in sec_data.get('symbols', []):
                b_sym = sym.get('binance_symbol', '')
                if b_sym and b_sym not in symbols:
                    symbols.append(b_sym)
        return symbols
    except Exception:
        # Fallback: 如果 taxonomy 文件不存在, 用最小核心集
        return ['NVDA', 'AMD', 'TSM', 'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'META', 'TSLA', 'PLTR']

# 从 taxonomy 动态生成 UNIVERSE
UNIVERSE = _load_universe_from_taxonomy()

# 为每个标的生成 SYMBOL_CONFIG (默认参数 + 覆盖)
SYMBOL_CONFIG = {}
for sym in UNIVERSE:
    cfg = dict(_DEFAULT_EXCHANGE_PARAMS)
    if sym in _SYMBOL_OVERRIDES:
        cfg.update(_SYMBOL_OVERRIDES[sym])
    SYMBOL_CONFIG[sym] = cfg

# weight 字段已废弃 — v3.0 由 PositionSizer.aggressive_stepped 动态分配
WEIGHTS = {sym: 0.0 for sym in UNIVERSE}

# 杠杆 (v3.0: 1.0x 纯现货无杠杆; weight 语义 = 资金预算占比)
LEVERAGE = 1.0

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


# ===== v3.0 策略版本 (5D_Macro_Sector_Swing) =====
# 冻结日期: 2026-08-19
# 验证基础: 4.5 年全周期回测 + 近 8 个月样本外前向盲测
# 回测结果: +57.13% 收益, MDD -50.34%, PF 1.11 (6h 持仓口径)
#
# 核心变更 (v2.0 → v3.0):
#   1. 信号: dual_mode_1h → 5d_swing (日线波段, 非日内)
#   2. 选股: 固定 SNDK/SPCX → 动态选股 Top 5 (行业轮动雷达)
#   3. 执行: 直接市价 → AntiTrap 执行器 (跳空 3 阶过滤)
#   4. 仓位: 固定 75/25 → 激进阶梯 40/30/20/5/5 = 100% 满仓
#   5. 出场: 3h EOD → 5D 时间退出 + 3.5% trailing + 5% hard SL
#   6. 杠杆: 1.0x 纯现货无杠杆 (零爆仓风险, 极致纯粹)
CURRENT_VERSION = StrategyVersion(
    version='v3.0',
    factor='5d_macro_sector_swing',
    factor_params={
        'hold_days': 5,               # 持仓 5 个交易日 (兜底熔断)
        'trailing_sl': 0.035,         # 3.5% 移动止损 (核心锁盈收割机)
        'timeframe': '1h',            # 1H K 线精度执行
        'macro_gate': 'QQQ > EMA20',  # 宏观大盘门控
        'gap_filter': [0.005, 0.030], # 防接盘: [直接入场上限, 取消下限]
        'session': '13:30 UTC 开盘入场 (夏令时)',
    },
    risk_params={
        'trailing_sl': 0.035,         # 3.5% 移动止损 (核心出场机制)
        'take_profit': 0.50,          # 硬止盈 50% (保险丝, 极少触发)
        'max_hold_days': 5,           # 持仓最长 5 个交易日
        'max_hold_hours': 120,        # 5 * 24 = 120h 兜底
        'max_positions': 5,           # 最大同时持仓 5 标的 (激进满仓)
        'max_daily_loss_pct': 0.08,   # 日亏限额 8%
        'max_drawdown_pct': 0.20,     # 最大回撤 20% 熔断
        'leverage': 1.0,              # 1.0x 纯现货无杠杆
    },
    allocation_params={
        'mode': 'aggressive_stepped',    # 激进阶梯 (用户指定生产实盘标准)
        'weights': [0.40, 0.30, 0.20, 0.05, 0.05],  # Top1-5 激进阶梯满仓
        'cash_reserve': 0.0,             # 0% 现金保留 (100% 满仓)
        'max_sector_exposure': 0.40,     # 单行业上限 40% (最多 2 只)
        'leverage': 1.0,                 # 1.0x 纯现货无杠杆
    },
    universe=UNIVERSE,
    notes='5D_Macro_Sector_Swing, 激进 5 槽位满仓版 (40/30/20/5/5) + 1.0x 纯现货, 冻结参数 2026-08-19',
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
