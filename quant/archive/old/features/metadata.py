"""
Feature Metadata Manager
=========================
每个特征的完整元信息：来源、更新频率、延迟、IC、状态。

用法:
    python features/metadata.py --list          # 列出所有特征元信息
    python features/metadata.py --update        # 从Feature Importance更新IC
    python features/metadata.py --show ret_6h   # 单特征详情
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd
from datetime import datetime
from pathlib import Path

DB_FEATURE = 'D:/XNLH/data/features.db'
DB_META = 'D:/XNLH/data/feature_metadata.db'

SCHEMA = """
CREATE TABLE IF NOT EXISTS feature_meta (
    name TEXT PRIMARY KEY,
    category TEXT,
    source TEXT,
    description TEXT,
    unit TEXT,
    update_freq TEXT,
    latency TEXT,
    lookback INTEGER,
    ic_6h REAL,
    ic_12h REAL,
    ic_24h REAL,
    monotonicity REAL,
    redundancy_group TEXT,
    status TEXT DEFAULT 'active',
    first_computed TEXT,
    last_updated TEXT,
    notes TEXT
);
"""


def init_db():
    conn = sqlite3.connect(DB_META)
    conn.executescript(SCHEMA)
    conn.close()


def register_feature(name, category, source, description, unit='',
                     update_freq='1H', latency='0', lookback=50):
    conn = sqlite3.connect(DB_META)
    now = datetime.now().isoformat()
    conn.execute("""
        INSERT OR REPLACE INTO feature_meta
        (name, category, source, description, unit, update_freq, latency,
         lookback, status, first_computed, last_updated)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)
    """, (name, category, source, description, unit, update_freq, latency,
          lookback, 'active', now, now))
    conn.commit()
    conn.close()


def update_ic(name, ic_6h=None, ic_12h=None, ic_24h=None, mono=None):
    conn = sqlite3.connect(DB_META)
    now = datetime.now().isoformat()
    updates = []
    params = []
    if ic_6h is not None:
        updates.append('ic_6h=?'); params.append(ic_6h)
    if ic_12h is not None:
        updates.append('ic_12h=?'); params.append(ic_12h)
    if ic_24h is not None:
        updates.append('ic_24h=?'); params.append(ic_24h)
    if mono is not None:
        updates.append('monotonicity=?'); params.append(mono)
    updates.append('last_updated=?'); params.append(now)
    params.append(name)
    conn.execute(f"UPDATE feature_meta SET {','.join(updates)} WHERE name=?", params)
    conn.commit()
    conn.close()


def update_redundancy(name, group):
    conn = sqlite3.connect(DB_META)
    conn.execute("UPDATE feature_meta SET redundancy_group=? WHERE name=?", (group, name))
    conn.commit()
    conn.close()


def get_feature(name):
    conn = sqlite3.connect(DB_META)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM feature_meta WHERE name=?", (name,)).fetchone()
    conn.close()
    return dict(row) if row else None


def list_features(category=None, status=None):
    conn = sqlite3.connect(DB_META)
    conn.row_factory = sqlite3.Row
    query = "SELECT * FROM feature_meta WHERE 1=1"
    params = []
    if category:
        query += " AND category=?"; params.append(category)
    if status:
        query += " AND status=?"; params.append(status)
    query += " ORDER BY category, name"
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def auto_register_from_store():
    """Auto-register features from Feature Store."""
    init_db()

    # Read feature columns from features.db
    conn = sqlite3.connect(DB_FEATURE)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(features_1h)").fetchall()
            if r[1] not in ('ts', 'symbol')]
    conn.close()

    # Category mapping
    categories = {
        'ret': ('price', 'OHLCV', '%', 'return'),
        'volatility': ('price', 'OHLCV', '%', 'volatility'),
        'dd': ('price', 'OHLCV', '%', 'drawdown'),
        'gain': ('price', 'OHLCV', '%', 'gain from low'),
        'green': ('price', 'OHLCV', 'ratio', 'green bar ratio'),
        'gap': ('price', 'OHLCV', '%', 'open vs prev close'),
        'body': ('price', 'OHLCV', 'ratio', 'candle body'),
        'upper': ('price', 'OHLCV', 'ratio', 'upper wick'),
        'lower': ('price', 'OHLCV', 'ratio', 'lower wick'),
        'range_pos': ('price', 'OHLCV', 'ratio', 'position in range'),
        'ema': ('trend', 'OHLCV', '%', 'EMA distance'),
        'rsi': ('trend', 'OHLCV', '0-100', 'RSI'),
        'streak': ('trend', 'OHLCV', 'count', 'consecutive direction'),
        'mom': ('trend', 'OHLCV', '%', 'momentum cross'),
        'vol_ratio': ('volume', 'OHLCV', 'ratio', 'volume vs average'),
        'vol_z': ('volume', 'OHLCV', 'z-score', 'volume Z-score'),
        'vol_change': ('volume', 'OHLCV', '%', 'volume change'),
        'vol_accel': ('volume', 'OHLCV', 'ratio', 'volume acceleration'),
        'vol_trend': ('volume', 'OHLCV', 'ratio', 'volume trend'),
        'range_ratio': ('price', 'OHLCV', 'ratio', 'range vs average'),
        'trend': ('regime', 'OHLCV', '0/1', 'trend regime'),
    }

    for col in cols:
        cat = 'other'
        source = 'OHLCV'
        unit = ''
        desc = col
        for prefix, (c, s, u, d) in categories.items():
            if col.startswith(prefix):
                cat, source, unit, desc = c, s, u, d
                break
        register_feature(col, cat, source, desc, unit)

    print(f'Registered {len(cols)} features')


def show_feature(name):
    f = get_feature(name)
    if not f:
        print(f'Not found: {name}')
        return
    print(f'\n{"="*50}')
    print(f'  {f["name"]}')
    print(f'{"="*50}')
    for k, v in f.items():
        if v is not None and k != 'name':
            print(f'  {k}: {v}')
    print()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--show', metavar='NAME')
    parser.add_argument('--update', action='store_true', help='Auto-register from Feature Store')
    parser.add_argument('--category', metavar='CAT')
    args = parser.parse_args()

    if args.update:
        auto_register_from_store()
    elif args.list:
        features = list_features(category=args.category)
        print(f'\n  {"Name":<25} {"Category":<10} {"Source":<10} {"IC_6h":>8} {"Status":<10}')
        print(f'  {"-"*65}')
        for f in features:
            ic = f'{f["ic_6h"]:+.4f}' if f["ic_6h"] else '  n/a'
            print(f'  {f["name"]:<25} {f["category"]:<10} {f["source"]:<10} {ic:>8} {f["status"]:<10}')
        print(f'\n  Total: {len(features)}')
    elif args.show:
        show_feature(args.show)
    else:
        parser.print_help()
