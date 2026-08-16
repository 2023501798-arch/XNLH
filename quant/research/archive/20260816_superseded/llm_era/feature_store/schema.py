"""
Feature Store Schema
====================
Unified feature storage. All raw data → standardized features.

Design principles:
  - Compute once, reuse everywhere
  - Time-indexed: any strategy can look up features at any point
  - Extensible: add new features without changing schema
  - Versioned: features can be updated without breaking existing code

Storage: SQLite table
  (timestamp, symbol, feature, value, computed_at)
"""
import sqlite3
from pathlib import Path

DB_PATH = '/opt/xnlh/data/feature_store.db'

SCHEMA = """
-- Raw feature values
CREATE TABLE IF NOT EXISTS features (
    timestamp TEXT NOT NULL,
    symbol TEXT NOT NULL,
    feature TEXT NOT NULL,
    value REAL,
    computed_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (timestamp, symbol, feature)
);

CREATE INDEX IF NOT EXISTS idx_feat_sym ON features(symbol);
CREATE INDEX IF NOT EXISTS idx_feat_name ON features(feature);
CREATE INDEX IF NOT EXISTS idx_feat_sym_feat ON features(symbol, feature);
CREATE INDEX IF NOT EXISTS idx_feat_ts ON features(timestamp);

-- Feature metadata (what each feature means)
CREATE TABLE IF NOT EXISTS feature_meta (
    name TEXT PRIMARY KEY,
    category TEXT,       -- price, volume, momentum, volatility, orderbook, cross
    description TEXT,
    unit TEXT,           -- ratio, bps, absolute, boolean
    window INTEGER,      -- lookback window used
    version INTEGER DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now'))
);

-- Computation log
CREATE TABLE IF NOT EXISTS compute_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    feature TEXT,
    symbol TEXT,
    rows_computed INTEGER,
    started_at TEXT,
    finished_at TEXT,
    status TEXT          -- ok, error
);
"""


def init_db():
    """Initialize the feature store database."""
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    conn.close()
    return DB_PATH


def get_conn():
    """Get a connection to the feature store."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def register_feature(conn, name, category, description, unit='ratio', window=None):
    """Register a feature in the metadata table."""
    conn.execute("""
        INSERT OR REPLACE INTO feature_meta (name, category, description, unit, window)
        VALUES (?, ?, ?, ?, ?)
    """, (name, category, description, unit, window))


def store_features(conn, symbol, feature_name, ts_values):
    """Store feature values. ts_values: list of (timestamp, value) tuples."""
    conn.executemany("""
        INSERT OR REPLACE INTO features (timestamp, symbol, feature, value)
        VALUES (?, ?, ?, ?)
    """, [(ts, symbol, feature_name, val) for ts, val in ts_values])


def query_feature(conn, symbol, feature_name, start=None, end=None):
    """Query feature values for a symbol."""
    sql = "SELECT timestamp, value FROM features WHERE symbol=? AND feature=?"
    params = [symbol, feature_name]
    if start:
        sql += " AND timestamp >= ?"
        params.append(start)
    if end:
        sql += " AND timestamp <= ?"
        params.append(end)
    sql += " ORDER BY timestamp"
    return conn.execute(sql, params).fetchall()


def query_features_df(conn, symbol, feature_names, start=None, end=None):
    """Query multiple features as a DataFrame."""
    import pandas as pd
    placeholders = ','.join(['?' for _ in feature_names])
    sql = f"""
        SELECT timestamp, feature, value FROM features
        WHERE symbol=? AND feature IN ({placeholders})
    """
    params = [symbol] + list(feature_names)
    if start:
        sql += " AND timestamp >= ?"
        params.append(start)
    if end:
        sql += " AND timestamp <= ?"
        params.append(end)
    sql += " ORDER BY timestamp"

    rows = conn.execute(sql, params).fetchall()
    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows, columns=['timestamp', 'feature', 'value'])
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    pivot = df.pivot(index='timestamp', columns='feature', values='value')
    return pivot


def list_features(conn, symbol=None):
    """List all available features."""
    if symbol:
        return conn.execute("""
            SELECT DISTINCT feature FROM features WHERE symbol=?
        """, (symbol,)).fetchall()
    else:
        return conn.execute("SELECT DISTINCT feature FROM features").fetchall()


def feature_stats(conn):
    """Get statistics about stored features."""
    rows = conn.execute("""
        SELECT feature, symbol, COUNT(*) as cnt,
               MIN(timestamp) as first_ts, MAX(timestamp) as last_ts
        FROM features
        GROUP BY feature, symbol
        ORDER BY feature, symbol
    """).fetchall()
    return rows
