"""
XNLH 集中配置
==============
所有路径、符号、参数统一管理。
优先使用环境变量，其次使用默认值。

用法:
    from config.settings import DB_ALPHA_OS, SYMBOLS, RISK_PARAMS
"""
import os
from pathlib import Path

# ============================================================
# 路径配置
# ============================================================

# 项目根目录
PROJECT_ROOT = Path(os.environ.get('XNLH_ROOT', 'D:/XNLH/quant'))
DATA_ROOT = Path(os.environ.get('XNLH_DATA_DIR', 'D:/XNLH/data'))

# 数据库路径
DB_ALPHA_OS = DATA_ROOT / 'alpha_os.db'
DB_CLEAN_DATA = DATA_ROOT / 'clean_data.db'
DB_TRADING_LOG = DATA_ROOT / 'trading_log.db'
DB_FEATURES = DATA_ROOT / 'features.db'
DB_KNOWLEDGE = DATA_ROOT / 'knowledge.db'
DB_ALPHA_REGISTRY = DATA_ROOT / 'alpha_registry.db'
DB_BINANCE_METRICS = DATA_ROOT / 'binance_metrics.db'
DB_MARKET_DATA = DATA_ROOT / 'market_data.duckdb'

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
SYMBOLS = ['BTC', 'HYPE', 'ZEC']

# 符号映射 (本地名 → 交易所名)
SYMBOL_MAP = {
    'BTC': 'BTC/USDT:USDT',
    'ETH': 'ETH/USDT:USDT',
    'HYPE': 'HYPE/USDT:USDT',
    'ZEC': 'ZEC/USDT:USDT',
}

# 价格符号映射 (用于回测数据)
PRICE_MAP = {
    'BTC': 'BTC-BINANCE',
    'HYPE': 'HYPE-BINANCE',
    'ZEC': 'ZEC-BINANCE',
}

# 交易所精度要求
EXCHANGE_PRECISION = {
    'BTC': {'step': 0.001, 'min_qty': 0.001, 'min_cost': 50},
    'HYPE': {'step': 0.01, 'min_qty': 0.01, 'min_cost': 5},
    'ZEC': {'step': 0.001, 'min_qty': 0.001, 'min_cost': 5},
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

# 仓位分配 (IC加权)
ALLOCATION_WEIGHTS = {
    'BTC': 0.30,
    'HYPE': 0.334,
    'ZEC': 0.366,
}

# 初始资金
INITIAL_CAPITAL = 547.41  # USDT (531.5 + 15.91)

# ============================================================
# 回测参数
# ============================================================

BACKTEST_PARAMS = {
    'fee': 0.0002,         # 0.02% Maker
    'slippage': 0.0005,    # 0.05% 滑点
    'bars_per_year': 1460, # 6H K线
    'leverage': 1.0,
}

# ============================================================
# 服务器配置
# ============================================================

SERVER_HOST = '43.160.193.84'
SERVER_USER = 'root'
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
