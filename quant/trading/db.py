import sqlite3
import os
from contextlib import contextmanager
from pathlib import Path

def get_db_path(db_name="trading_log.db") -> str:
    """Resolve absolute database path using config or environment variable."""
    env_dir = os.environ.get('XNLH_DATA_DIR')
    if env_dir:
        return os.path.join(env_dir, db_name)
    try:
        from config.settings import DATA_ROOT
        return str(DATA_ROOT / db_name)
    except ImportError:
        base = os.path.join(os.path.dirname(__file__), '..', 'data')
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
