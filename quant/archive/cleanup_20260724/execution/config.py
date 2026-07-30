"""
执行系统配置
"""
import os

# OKX Sub-Account API
OKX_CONFIG = {
    'api_key': os.getenv('OKX_SUB_API_KEY', ''),
    'secret_key': os.getenv('OKX_SUB_SECRET', ''),
    'passphrase': os.getenv('OKX_SUB_PASSPHRASE', ''),
}

# 策略参数（冻结）— ask_pressure_regime: imbalance<-0.3 + 排除uptrend + 排除high_vol
STRATEGY_CONFIG = {
    'signal': 'ask_pressure_regime',
    'threshold': 0.3,
    'direction': 'short',
    'tp_pct': 0.005,       # 0.5%
    'sl_pct': 0.01,        # 1%
    'max_hold_hours': 4,
    'pos_pct': 0.10,       # 10% per position
    'leverage': 5,
    'slippage_bps': 2.0,
}

# 标的（排除 AAVE）
SYMBOLS = [
    'SNDK/USDT:USDT', 'MU/USDT:USDT', 'SKHYNIX/USDT:USDT',
    'HYPE/USDT:USDT', 'ZEC/USDT:USDT', 'SPCX/USDT:USDT',
    'XAU/USDT:USDT', 'SOXL/USDT:USDT', 'SOL/USDT:USDT',
    'BTC/USDT:USDT', 'ETH/USDT:USDT',
]

# 风控
RISK_CONFIG = {
    'max_consecutive_losses': 8,    # 连亏8笔暂停
    'cooldown_minutes': 60,         # 暂停1小时
    'max_daily_loss_pct': 0.04,    # 日亏损超过账户4%停止
    'max_slippage_bps': 15,         # 滑点报警阈值
    'max_consecutive_slippage': 3,  # 连续3笔大滑点停止
    'max_positions': 10,            # 最多同时10个仓位
    'spread_filter_bps': 50,        # 价差过滤阈值
}

# 数据库（服务器路径）
DB_PATH = '/opt/xnlh/data/trading.db'
ORDERBOOK_DB = '/opt/xnlh/data/orderbook.db'

# 数据新鲜度
DATA_FRESHNESS_MAX_SECONDS = 30  # 数据超过30秒不交易

# 报警
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID', '')
