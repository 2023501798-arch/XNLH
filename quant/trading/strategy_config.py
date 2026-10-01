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

def register_symbol(symbol: str, config: Dict[str, Any], weight: float = None,
                    persist: bool = True):
    """注册或动态更新标的交易配置 (选股池桥接入口, 2026-08-22 验收立项)

    - SYMBOL_CONFIG 原地更新 (USDT 全名与 base 双别名)
    - weight 给定时: 原地更新 WEIGHTS (portfolio.FIXED_IC 是同一对象引用,
      原地改才能让组合层当期生效) 并同步 UNIVERSE 活跃列表
    - persist=True 时写入 trading_log.db pool_symbols 表, 引擎重启后自动装载
    """
    SYMBOL_CONFIG[symbol] = config
    base = symbol.replace('USDT', '')
    if base != symbol:
        SYMBOL_CONFIG.setdefault(base, config)
    if weight is not None:
        w_val = float(weight)
        if not (0.0 <= w_val <= 1.0 + 1e-6):
            raise ValueError(f"Weight {w_val} for {symbol} must be between 0.0 and 1.0")
        config['weight'] = w_val
        WEIGHTS[symbol] = w_val
        if base != symbol:
            WEIGHTS.setdefault(base, w_val)
        if symbol not in UNIVERSE:
            UNIVERSE.append(symbol)
    if persist:
        try:
            import json as _json
            from trading.db import get_connection
            # V25.3 验收修复: 持久化键统一 base 名 — 旧实现先插 symbol 行又无条件
            # 按 base 别名 DELETE, 调用方传 base 名时等于自删, 写入静默丢失。
            _key = symbol[:-4] if symbol.endswith('USDT') else symbol
            with get_connection("trading_log.db") as conn:
                conn.execute(
                    '''CREATE TABLE IF NOT EXISTS pool_symbols (
                        symbol TEXT PRIMARY KEY,
                        config TEXT NOT NULL,
                        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                    )''')
                conn.execute(
                    'INSERT OR REPLACE INTO pool_symbols (symbol, config) VALUES (?, ?)',
                    (_key, _json.dumps(config, sort_keys=True)))
                conn.commit()
        except Exception as e:
            # 持久化失败不阻断内存生效 — 但要喊出来, 重启后会回退旧池
            # (2026-08-23 审计修复: stdout 无人订阅, 接 Telegram 告警通道)
            print(f'  [PoolBridge] WARNING: {symbol} 配置持久化失败: {e}')
            try:
                from trading.alert import TelegramAlert
                TelegramAlert().error(
                    f'[pool] {symbol} 配置持久化失败, 引擎重启将回退旧池: '
                    f'{type(e).__name__}: {str(e)[:120]}')
            except Exception:
                pass


def load_pool_overrides():
    """启动时从 trading_log.db 装载桥接池配置 (2026-08-22 验收)

    覆盖顺序: 代码字面量(引导默认) ← pool_symbols 表。任何数据库异常静默
    回退字面量默认 (fail-open 到已知安全值 SNDK/SPCX)。引擎为资金安全采用
    重启装载制, 不做热切换 — 换池后由运维在安全时段(避开 14-16UTC)重启。
    """
    try:
        import json as _json
        from trading.db import get_connection
        with get_connection("trading_log.db") as conn:
            conn.execute(
                '''CREATE TABLE IF NOT EXISTS pool_symbols (
                    symbol TEXT PRIMARY KEY,
                    config TEXT NOT NULL,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )''')
            rows = conn.execute('SELECT symbol, config FROM pool_symbols').fetchall()
        if not rows:
            return 0
        for sym, cfg_json in rows:
            cfg = _json.loads(cfg_json)
            SYMBOL_CONFIG[sym] = cfg
            base = sym.replace('USDT', '')
            if base != sym:
                SYMBOL_CONFIG.setdefault(base, cfg)
        fresh = _active_pool_symbols(rows)
        UNIVERSE[:] = fresh
        WEIGHTS.clear()
        for sym in fresh:
            WEIGHTS[sym] = float(SYMBOL_CONFIG[sym].get('weight', 1.0 / len(fresh)))
        return len(fresh)
    except Exception as e:
        # 2026-08-23 审计修复 (P1): fail-open 到字面量默认池是静默分叉点 —
        # 面板直读表显示新池 / 引擎交易旧池。必须推送 Telegram 让运维可见。
        print(f'  [PoolBridge] 池配置装载失败, 使用代码默认池: {e}')
        try:
            from trading.alert import TelegramAlert
            TelegramAlert().error(
                f'[pool] 装载失败, 引擎回退代码默认池 SNDK/SPCX (面板可能显示新池 — 立即核对): '
                f'{type(e).__name__}: {str(e)[:150]}')
        except Exception:
            pass
        return 0


def _active_pool_symbols(rows):
    seen = []
    for sym, cfg_json in rows:
        cfg = {}
        try:
            import json as _json2
            cfg = _json2.loads(cfg_json)
        except Exception:
            pass
        if cfg.get('active', True) and sym not in seen:
            seen.append(sym)
    return seen


# 策略执行行为协议 (Strategy Behavior Protocol)
# 将原先散落在引擎各处的时序假设施加解耦收敛, 使得换策略时仅需提供自定义行为参数
DEFAULT_BEHAVIOR_PARAMS = {
    'dedup_bucket': 'day',               # 信号去重口径: 'day'=每日每标的一笔, 'hour'=每小时一笔, None=不去重
    'reversal_mode': 'close_only',       # 反转信号行为: 'close_only'=平仓不开新仓, 'full_reverse'=平仓并反手开仓
    'late_entry_max_min': 65,            # 迟到入场门限 (分钟): 超过则拒入, None=不拦截
    'eod': {'US': 20, 'KR': 6},          # EOD 强制平仓清盘时刻 (UTC hour)
    'session_start': {'US': 13, 'KR': 0},# 会话启动时刻 (UTC hour)
    'holiday_guard': True,               # 是否启用美股休市/假日拦截
    'min_history_bars': 72,              # 信号评估所需最小历史 bar 数量
}


@dataclass
class StrategyVersion:
    """Strategy configuration version."""
    version: str
    factor: str
    factor_params: Dict[str, Any]
    risk_params: Dict[str, Any]
    allocation_params: Dict[str, Any]
    universe: list
    behavior_params: Dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_BEHAVIOR_PARAMS))
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    notes: str = ''
    # T-57 (2026-09-15): 显示名与契约 ID 分离 —— `factor` 是注册名 / DB 主键 (冻结不改),
    # `factor_display` 仅供面板 / 引擎日志 / 告警展示, 不参与任何寻址或落库比对。
    factor_display: str = ''

    def to_dict(self) -> dict:
        return {
            'version': self.version,
            'factor': self.factor,
            'factor_display': self.factor_display or self.factor,
            'factor_params': self.factor_params,
            'risk_params': self.risk_params,
            'allocation_params': self.allocation_params,
            'universe': self.universe,
            'behavior_params': self.behavior_params,
            'created_at': self.created_at.isoformat(),
            'notes': self.notes,
        }


# Current strategy version
CURRENT_VERSION = StrategyVersion(
    version='v2.0',
    # 契约 ID: FactorRegistry 注册名 + universe.db 主键 + trades.alpha_name。
    # 2026-08-15 冻结发布; 改名需数据迁移且会断裂全部历史评估 → 保持不动 (见 DEC-20260915-03)。
    factor='dual_mode_1h',
    # 显示名 (T-57, 2026-09-15): 面板 / 引擎日志 / 告警统一展示此名, 与契约 ID 解耦。
    factor_display='momentum_breakout',
    behavior_params=dict(DEFAULT_BEHAVIOR_PARAMS),
    factor_params={
        'hold_hours': 3,
        'wick_threshold': 0.38,
        'body_threshold': 0.55,
        # Mode A 插针洗盘退役 (2026-09-15): 显式声明而非依赖函数默认值,
        # 使实盘配置与 presets.BREAKOUT_V20_SIGNAL 可在 param_audit 中逐项对齐。
        'enable_sweep': False,
        'timeframe': '1h',
        'session': '13:00-20:00 UTC (美股开盘), 入场窗 14-16 点',
    },
    risk_params={
        'fixed_sl': 0.03,          # 硬止损 3% (动态SL=极值±0.3% 优先)
        'trailing_sl': 0.015,      # 移动止损 1.5%
        'be_threshold': 0.015,     # 三段式保本启动门槛 (1.5%)
        'be_buffer': 0.002,        # 保本缓冲 (+0.2% 覆盖手续费与滑点)
        'take_profit': 0.08,       # 硬止盈 8% (2026-09-12 用户指令: 从 15% 调至 8%; 交易所TP单+引擎兜底双执行, 日常出场仍靠 trailing)
        'max_hold_hours': 3,       # 冻结约束: 持仓最长 3 小时 (20:00 UTC EOD 硬平仓由引擎独立执行)
        # 2026-08-23 用户指令: 池驱动并发 — 有几个信号交易几个 (Top5 池全接)。
        # 旧值 2 是 SNDK/SPCX 双标的时代遗留, 5 标的池下会静默丢弃第 3+ 个信号。
        # 风险包络不变: weight=保证金预算占比, Σw≡1.0 → 满池保证金仍=100% 资金;
        # 单仓缩小至 20%, 集中度下降。韩股窗 3 标的相关性风险已在 DECISIONS 记录。
        'max_positions': 5,
    },
    allocation_params={
        'mode': 'fixed_weights',
        'weights': WEIGHTS,
        'leverage': LEVERAGE,
        'max_position_pct': 0.80,
    },
    universe=UNIVERSE,
    notes='momentum_breakout (契约 ID dual_mode_1h), 冻结参数 2026-08-15 (108组扫描平原中心)',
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
