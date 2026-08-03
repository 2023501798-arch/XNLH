import sys
import os

# ---------------------------------------------------------
# 进程锁（Process Lock）：确保 Real 引擎单例运行，防止重复启动导致双倍仓位
# ---------------------------------------------------------
lock_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'real_engine.lock')
try:
    lock_fd = open(lock_file_path, 'w')
    if os.name == 'posix':
        import fcntl
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    else:
        import msvcrt
        msvcrt.locking(lock_fd.fileno(), msvcrt.LK_NBLCK, 1)
except Exception as e:
    print(f"CRITICAL: 另一个 Real 引擎进程正在运行中！获取进程锁失败: {e}")
    sys.exit(1)

# Add local path for import resolution
cur_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, cur_dir)
sys.path.insert(0, '/opt/xnlh')  # Remote server path

# Load environment variables
from dotenv import load_dotenv
load_dotenv(os.path.join(cur_dir, '.env'))
load_dotenv('/opt/xnlh/.env')  # Remote server fallback

# Only set XNLH_DATA_DIR if not already defined (let .env take precedence)
if 'XNLH_DATA_DIR' not in os.environ:
    os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

from trading.engine import TradingEngine

api_key = os.getenv('BINANCE_API_KEY')
api_secret = os.getenv('BINANCE_API_SECRET')

if not api_key or not api_secret:
    print("CRITICAL: BINANCE_API_KEY or BINANCE_API_SECRET not found in environment!")
    sys.exit(1)

print("Starting REAL Trading Engine (Binance Futures)...")
# Singapore server has direct connection to Binance, no proxy needed
engine = TradingEngine(mode='real', api_key=api_key, api_secret=api_secret)
engine.run(interval=10)
