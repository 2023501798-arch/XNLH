"""
Shadow Trading 配置

MODE=SHADOW: 只读，不下单
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# 加载 .env
env_path = Path(__file__).parent.parent / '.env'
if env_path.exists():
    load_dotenv(env_path)

# 运行模式
MODE = 'SHADOW'

# OKX API（只读）
OKX_CONFIG = {
    'api_key': os.getenv('OKX_API_KEY', ''),
    'secret_key': os.getenv('OKX_API_SECRET', ''),
    'passphrase': os.getenv('OKX_PASSPHRASE', ''),
}

# 策略配置
STRATEGY_CONFIG = {
    'symbol': 'BTC-USDT-SWAP',
    'bar': '4H',
    'warmup_bars': 300,
}

# 风控配置
RISK_CONFIG = {
    'max_drawdown': 0.25,
    'daily_loss_limit': 0.05,
    'consecutive_loss_limit': 5,
}

# Telegram 配置
TELEGRAM_CONFIG = {
    'bot_token': os.getenv('TELEGRAM_BOT_TOKEN', ''),
    'chat_id': os.getenv('TELEGRAM_CHAT_ID', ''),
}

# 日志配置
LOG_DIR = Path('D:/XNLH/quant/logs')
REPORT_DIR = Path('D:/XNLH/quant/reports')
