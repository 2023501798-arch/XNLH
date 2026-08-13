import sys
import os

# ---------------------------------------------------------
# 进程锁（Process Lock）：确保 Shadow 引擎单例运行，防止重复启动
# ---------------------------------------------------------
lock_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'shadow_engine.lock')
try:
    lock_fd = open(lock_file_path, 'w')
    if os.name == 'posix':
        import fcntl
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    else:
        import msvcrt
        msvcrt.locking(lock_fd.fileno(), msvcrt.LK_NBLCK, 1)
except Exception as e:
    print(f"CRITICAL: 另一个 Shadow 引擎进程正在运行中！获取进程锁失败: {e}")
    sys.exit(1)

# Add local path for import resolution
cur_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, cur_dir)
sys.path.insert(0, '/opt/xnlh')  # Remote server path

# Load environment variables
from dotenv import load_dotenv
load_dotenv(os.path.join(cur_dir, '.env'))
load_dotenv('/opt/xnlh/.env')  # Remote server fallback

if 'XNLH_DATA_DIR' not in os.environ:
    os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

from trading.engine import TradingEngine

if __name__ == '__main__':
    print("Starting SHADOW Trading Engine...")
    engine = TradingEngine(mode='shadow')
    engine.run(interval=300)
