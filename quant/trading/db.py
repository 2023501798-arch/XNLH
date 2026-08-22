import sqlite3
import os
from contextlib import contextmanager
from pathlib import Path

def get_db_path(db_name="trading_log.db") -> str:
    """Resolve absolute database path using config or environment variable."""
    try:
        from config.settings import DATA_ROOT
        root = str(DATA_ROOT)
        # 2026-08-23 服务器实测: settings 默认值是硬编码 Win 盘符路径, 无 env 的
        # Linux 进程 (cron/手动 run_daily) 会把它当相对路径, 在 cwd 下建出 "D:"
        # 目录树写库 (桥接静默写歪) — posix 上拒绝盘符路径, 走 env/模块相对回退
        if os.name == 'posix' and len(root) > 1 and root[1] == ':':
            raise ValueError('Windows drive path on posix')
        return os.path.join(root, db_name)
    except Exception:
        # Fallback: env 优先, 否则模块相对 (quant/trading → 项目根/data, 服务器即 /opt/xnlh/data)
        base = os.environ.get('XNLH_DATA_DIR') or os.path.abspath(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'data'))
        return os.path.join(base, db_name)

@contextmanager
def get_connection(db_name="trading_log.db"):
    """Context manager for SQLite connections. Rollbacks on errors and guarantees connection close."""
    db_path = get_db_path(db_name)
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        # Enable WAL mode for concurrency between trading loop, data collector and dashboard Flask app
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()
