"""
XNLH 集中配置
==============
所有路径、符号、参数统一管理。
优先使用环境变量，其次使用默认值。

⚠️ 漂移提示 (2026-08-04 标注):
  本文件是历史配置入口, 部分值与生产权威源存在差异:
  - 策略参数权威源: trading/strategy_config.py (v1.1, CURRENT_VERSION)
  - 回测参数权威源: backtest/presets.py (v2.0 冻结) / 调用方显式传参 (研究回测)
  - 服务器SSH用户: 实际为 'ubuntu' (非本文件的 'root')
  - DB_MARKET_DATA: 指向已删除的 duckdb 文件, 不再使用
  本文件仅作路径/符号参考, 生产参数以 strategy_config.py 为准。

用法:
    from config.settings import DB_ALPHA_OS, SYMBOLS, RISK_PARAMS
"""
import os
from pathlib import Path

# ============================================================
# 路径配置
# ============================================================

# 项目根目录
# 2026-08-23 服务器实测: 硬编码 Win 盘符默认值在无 env 的 Linux 进程 (cron/手动
# run_daily) 里被当相对路径处理, 在 cwd 下建出 "D:" 目录树 (桥接静默写歪) —
# posix 且无 env 时回退模块相对路径 (config/settings.py → quant / XNLH根/data)
if os.environ.get('XNLH_ROOT'):
    PROJECT_ROOT = Path(os.environ['XNLH_ROOT'])
elif os.name == 'posix':
    PROJECT_ROOT = Path(__file__).resolve().parents[1]
else:
    PROJECT_ROOT = Path('D:/XNLH/quant')

def _has_valid_db(p: Path) -> bool:
    try:
        return p.exists() and any(f.is_file() and f.stat().st_size > 1024 for f in p.glob('*.db'))
    except Exception:
        return False

if os.environ.get('XNLH_DATA_DIR'):
    DATA_ROOT = Path(os.environ['XNLH_DATA_DIR'])
elif _has_valid_db(PROJECT_ROOT / 'data'):
    DATA_ROOT = (PROJECT_ROOT / 'data').resolve()
elif _has_valid_db(PROJECT_ROOT / 'quant' / 'data'):
    DATA_ROOT = (PROJECT_ROOT / 'quant' / 'data').resolve()
elif os.name == 'posix':
    DATA_ROOT = Path(__file__).resolve().parents[2] / 'data'
else:
    DATA_ROOT = Path('D:/XNLH/quant/data')

# 数据库路径
DB_ALPHA_OS = DATA_ROOT / 'alpha_os.db'
DB_CLEAN_DATA = DATA_ROOT / 'clean_data.db'
DB_TRADING_LOG = DATA_ROOT / 'trading_log.db'
DB_FEATURES = DATA_ROOT / 'features.db'
DB_KNOWLEDGE = DATA_ROOT / 'knowledge.db'
DB_ALPHA_REGISTRY = DATA_ROOT / 'alpha_registry.db'
DB_BINANCE_METRICS = DATA_ROOT / 'binance_metrics.db'
# DB_MARKET_DATA: duckdb 文件已删除, 不再使用

# 日志目录
LOG_DIR = PROJECT_ROOT / 'logs'
LOG_DIR.mkdir(parents=True, exist_ok=True)

# 报告目录
REPORT_DIR = PROJECT_ROOT / 'reports'
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# 备份目录
BACKUP_DIR = DATA_ROOT / 'backup'
BACKUP_DIR.mkdir(parents=True, exist_ok=True)

# ============================================================
# 交易配置
# ============================================================

# 交易标的
from trading.strategy_config import UNIVERSE as SYMBOLS

# 符号映射 (本地名 → 交易所名)
SYMBOL_MAP = {
    'HYPE': 'HYPE/USDT:USDT',
    'ZEC': 'ZEC/USDT:USDT',
    'ETH': 'ETH/USDT:USDT',
}

# 价格符号映射 (用于回测数据)
PRICE_MAP = {
    'HYPE': 'HYPE-BINANCE',
    'ZEC': 'ZEC-BINANCE',
    'ETH': 'ETH-BINANCE',
}

# ============================================================
# 策略参数
# ============================================================

# 当前因子
FACTOR_NAME = 'oiv_chg_6h'
FACTOR_PARAMS = {
    'lookback': 24,        # 24根6H K线 = 6天
    'threshold': 20,       # 20%分位
    'timeframe': '6h',
}

# 风控参数
RISK_PARAMS = {
    'fixed_sl': 0.05,      # 5% 固定止损
    'trailing_sl': 0.04,   # 4% 移动止损
    'take_profit': 0.05,   # 5% 止盈
    'max_hold_hours': 24,  # 最大持仓24小时
    'max_positions': 3,    # 最大3个同时持仓
}

# 仓位分配 — 从 strategy_config 导入
from trading.strategy_config import WEIGHTS as ALLOCATION_WEIGHTS

# 初始资金
INITIAL_CAPITAL = 547.41  # USDT (531.5 + 15.91)

# ============================================================
# 回测参数
# ============================================================

# ⚠️ 漂移: 此处 fee=0.02% 为旧值; 实际回测引擎 SLTPEngine 使用 fee=0.05%
# 权威源: backtest/engine.py SLTPEngine 构造函数 + CLAUDE.md
BACKTEST_PARAMS = {
    'fee': 0.0002,         # 0.02% Maker (旧值, 回测引擎实际用 0.05%)
    'slippage': 0.0005,    # 0.05% 滑点
    'bars_per_year': 1460, # 6H K线
    'leverage': 1.0,
}

# ============================================================
# 服务器配置
# ============================================================

SERVER_HOST = '8.219.7.110'
SERVER_USER = 'admin'
SERVER_XNLH_DIR = '/opt/xnlh'

# ============================================================
# Dashboard配置
# ============================================================

DASHBOARD_PORT = 5002
DASHBOARD_HOST = '0.0.0.0'

# ============================================================
# Telegram配置
# ============================================================

TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')
TELEGRAM_CHAT_ID = os.environ.get('TELEGRAM_CHAT_ID', '')

# ============================================================
# 辅助函数
# ============================================================

def get_db_path(db_name: str) -> Path:
    """获取数据库完整路径"""
    return DATA_ROOT / db_name


def get_server_path(local_path: str) -> str:
    """将本地路径转换为服务器路径"""
    relative = Path(local_path).relative_to(PROJECT_ROOT)
    return f"{SERVER_XNLH_DIR}/{relative}".replace('\\', '/')


def ensure_dir(path: Path) -> Path:
    """确保目录存在"""
    path.mkdir(parents=True, exist_ok=True)
    return path


# ============================================================
# 打印配置摘要
# ============================================================

if __name__ == '__main__':
    print('='*60)
    print('XNLH Configuration')
    print('='*60)
    print(f'Project Root: {PROJECT_ROOT}')
    print(f'Data Root:    {DATA_ROOT}')
    print(f'Symbols:      {SYMBOLS}')
    print(f'Factor:       {FACTOR_NAME}')
    print(f'Capital:      {INITIAL_CAPITAL} USDT')
    print(f'Server:       {SERVER_HOST}')
    print(f'Dashboard:    :{DASHBOARD_PORT}')
    print()
    print('Databases:')
    for name, path in [
        ('alpha_os', DB_ALPHA_OS),
        ('clean_data', DB_CLEAN_DATA),
        ('trading_log', DB_TRADING_LOG),
        ('features', DB_FEATURES),
        ('knowledge', DB_KNOWLEDGE),
        ('alpha_registry', DB_ALPHA_REGISTRY),
    ]:
        exists = '✓' if path.exists() else '✗'
        print(f'  {exists} {name}: {path}')
    print('='*60)
