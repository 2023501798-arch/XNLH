"""
量化交易系统配置
"""

from pathlib import Path

# 路径
PROJECT_DIR = Path(__file__).parent
DATA_DIR = PROJECT_DIR / "data"
LOG_DIR = PROJECT_DIR / "logs"

# 创建目录
DATA_DIR.mkdir(exist_ok=True)
LOG_DIR.mkdir(exist_ok=True)

# 策略参数
STRATEGY_CONFIG = {
    # 标的
    'symbol': 'BTC-USDT-SWAP',
    'bar': '4H',

    # SMC 参数
    'swing_lookback': 5,
    'ob_lookback': 10,
    'fvg_min_pct': 0.002,
    'atr_period': 14,

    # EMA 过滤
    'ema_fast': 50,
    'ema_slow': 200,

    # 仓位管理
    'position_size': 0.5,      # 50% 仓位
    'leverage': 4.0,           # 4x 杠杆
    'exposure': 2.0,           # 200% 暴露

    # 止损止盈
    'stop_loss': 0.02,         # 2% 止损
    'trailing_stop': 0.03,     # 3% 移动止损
    'take_profit': 0.04,       # 4% 止盈
    'trail_trigger': 0.01,     # 1% 触发移动止损

    # 信号过滤
    'min_confidence': 70,      # 最低置信度
    'cooldown_bars': 15,       # 冷却期
    'max_hold_bars': 50,       # 最大持仓时间
}

# 风控参数
RISK_CONFIG = {
    'max_drawdown': 0.25,      # 最大回撤 25%
    'daily_loss_limit': 0.05,  # 单日亏损限制 5%
    'consecutive_loss_limit': 5,  # 连败限制
    'cooldown_hours': 24,      # 冷却时间
}

# 交易所选择
EXCHANGE = 'okx'  # 'okx' 或 'binance'

# OKX 配置
OKX_CONFIG = {
    'api_key': 'bb191e05-0f39-44c7-aff1-5221e20f1430',
    'secret_key': '6BF2EA8A35AE60D0A0248D94F4AE655C',
    'passphrase': 'Dongerssxx.1',
    'base_url': 'https://www.okx.com',
    'ws_url': 'wss://ws.okx.com:8443/ws/v5/public',
    'http_proxy': 'http://127.0.0.1:7892',
}

# 币安配置
BINANCE_CONFIG = {
    'api_key': '',      # 待填写
    'api_secret': '',   # 待填写
    'testnet': True,    # 测试网
    'http_proxy': 'http://127.0.0.1:7892',
}

# 通知配置
NOTIFY_CONFIG = {
    'telegram_bot_token': '',
    'telegram_chat_id': '',
    'enabled': True,
}

# Dashboard 配置
DASHBOARD_CONFIG = {
    'host': '0.0.0.0',
    'port': 5002,
    'api_key': '',
}

# 日志配置
LOG_CONFIG = {
    'level': 'INFO',
    'file': str(LOG_DIR / 'quant.log'),
    'max_bytes': 10 * 1024 * 1024,  # 10MB
    'backup_count': 5,
}
