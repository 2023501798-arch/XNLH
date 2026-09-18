"""
期权子项目配置
"""
import os
from dotenv import load_dotenv

# 加载主项目 .env (复用币安 API Key)
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

# === 币安期权 API ===
EAPI_BASE = 'https://eapi.binance.com/eapi/v1'

# === API 凭证 (复用主项目; 期权交易需单独开通权限) ===
BINANCE_API_KEY = os.getenv('BINANCE_API_KEY', '')
BINANCE_API_SECRET = os.getenv('BINANCE_API_SECRET', '')

# === 数据存储 ===
DATA_DIR = os.path.join(os.path.dirname(__file__), 'data')
DB_PATH = os.path.join(DATA_DIR, 'options.db')

# === 默认参数 ===
DEFAULT_UNDERLYINGS = ['BTCUSDT', 'ETHUSDT']
DEFAULT_RISK_FREE_RATE = 0.045  # 无风险利率 (美元短期国债近似)
REQUEST_TIMEOUT = 15  # 秒
REQUEST_RETRIES = 3

def ensure_dirs():
    """惰性创建数据目录 (使用方在读写 DATA_DIR/DB_PATH 前调用)"""
    os.makedirs(DATA_DIR, exist_ok=True)

# P12 修复 (2026-08-22 回炉): 模块顶层 os.makedirs 移入 ensure_dirs(), 消除 import 期副作用, 使用方按需惰性调用
