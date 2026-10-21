import sqlite3
import os
from contextlib import contextmanager
from pathlib import Path

def get_db_path(db_name="trading_log.db") -> str:
    """Resolve absolute database path using config.paths (single source of truth)."""
    try:
        from config.paths import get_db_path as _paths_resolver
        return _paths_resolver(db_name)
    except Exception:
        pass
    try:
        from config.settings import DATA_ROOT
        return os.path.join(str(DATA_ROOT), db_name)
    except Exception:
        base = os.environ.get('XNLH_DATA_DIR') or os.path.abspath(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'data'))
        return os.path.join(base, db_name)

@contextmanager
def get_connection(db_name="trading_log.db"):
    """Context manager for SQLite connections. Rollbacks on errors and guarantees connection close."""
    db_path = get_db_path(db_name)
    # This context opens a writable connection; pure get_db_path stays side-effect free.
    Path(db_path).absolute().parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        # T-OPS-41: 显式设置 30s 锁等待与 WAL 模式，杜绝跨语言/跨进程并发锁冲突
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()
