"""
Feature Store v3 - Local Version
Reads from local DuckDB, writes to local SQLite.
All vectorized, no for loops.

Usage:
    python features/store.py --build
    python features/store.py --list
    python features/store.py --query BTC-USDT-SWAP ret_6h
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
import duckdb
import sqlite3
import pandas as pd
import numpy as np
from pathlib import Path

DB_DUCKDB = 'D:/XNLH/data/market_data_server.duckdb'
DB_FEATURE = 'D:/XNLH/data/features.db'

FEATURE_COLS = [
    'ret_3h','ret_6h','ret_12h','ret_24h','ret_48h',
    'volatility_3h','volatility_6h','volatility_12h','volatility_24h','volatility_48h',
    'dd_6h','dd_12h','dd_24h','dd_48h',
    'gain_6h','gain_12h','gain_24h','gain_48h',
    'green_3h','green_6h','green_12h','green_24h','green_48h',
    'gap','body_ratio','body_dir',
    'upper_wick','lower_wick',
    'range_pos_20','range_pos_50',
    'ema_10_dist','ema_20_dist','ema_50_dist',
    'ema_10_20','ema_20_50','ema_10_50',
    'ema20_slope','ema50_slope',
    'rsi','streak',
    'mom_3_12','mom_6_24','mom_12_48',
    'vol_ratio_3h','vol_ratio_6h','vol_ratio_12h','vol_ratio_24h','vol_ratio_48h',
    'vol_z','vol_change','vol_accel','vol_trend',
    'range_ratio_3h','range_ratio_6h','range_ratio_12h','range_ratio_24h',
    'trend_bull','trend_bear','vol_regime',
]


def compute_features(df):
    close = df['close']
    ret = close.pct_change()
    high = df['high']
    low = df['low']
    open_ = df['open']
    vol = df['vol']
    range_bar = high - low
    body = close - open_
    vol_ma20 = vol.rolling(20).mean()

    feat = pd.DataFrame(index=df.index)

    for w in [3, 6, 12, 24, 48]:
        feat['ret_' + str(w) + 'h'] = close.pct_change(w)
        feat['volatility_' + str(w) + 'h'] = ret.rolling(w).std()

    for w in [6, 12, 24, 48]:
        feat['dd_' + str(w) + 'h'] = close / close.rolling(w).max() - 1
        feat['gain_' + str(w) + 'h'] = close / close.rolling(w).min() - 1

    for w in [3, 6, 12, 24, 48]:
        feat['green_' + str(w) + 'h'] = (ret > 0).rolling(w).mean()

    feat['gap'] = open_ / close.shift(1) - 1
    feat['body_ratio'] = body.abs() / (range_bar + 1e-10)
    feat['body_dir'] = np.sign(body)
    upper = high - close.clip(lower=open_)
    lower = close.clip(upper=open_) - low
    feat['upper_wick'] = upper / (range_bar + 1e-10)
    feat['lower_wick'] = lower / (range_bar + 1e-10)

    for w in [20, 50]:
        h_max = high.rolling(w).max()
        l_min = low.rolling(w).min()
        feat['range_pos_' + str(w)] = (close - l_min) / (h_max - l_min + 1e-10)

    for span in [10, 20, 50]:
        feat['ema_' + str(span) + '_dist'] = close / close.ewm(span=span).mean() - 1

    ema10 = close.ewm(span=10).mean()
    ema20 = close.ewm(span=20).mean()
    ema50 = close.ewm(span=50).mean()
    feat['ema_10_20'] = ema10 / ema20 - 1
    feat['ema_20_50'] = ema20 / ema50 - 1
    feat['ema_10_50'] = ema10 / ema50 - 1
    feat['ema20_slope'] = ema20.pct_change(3)
    feat['ema50_slope'] = ema50.pct_change(6)

    delta = close.diff()
    gain_r = delta.where(delta > 0, 0).rolling(14).mean()
    loss_r = (-delta.where(delta < 0, 0)).rolling(14).mean()
    feat['rsi'] = 100 - (100 / (1 + gain_r / (loss_r + 1e-10)))
    feat['streak'] = np.sign(ret).rolling(10).sum()

    feat['mom_3_12'] = close.pct_change(3) - close.pct_change(12)
    feat['mom_6_24'] = close.pct_change(6) - close.pct_change(24)
    feat['mom_12_48'] = close.pct_change(12) - close.pct_change(48)

    for w in [3, 6, 12, 24, 48]:
        feat['vol_ratio_' + str(w) + 'h'] = vol / vol.rolling(w).mean()

    feat['vol_z'] = (vol - vol_ma20) / (vol.rolling(20).std() + 1e-10)
    feat['vol_change'] = vol.pct_change(1)
    feat['vol_accel'] = feat['vol_ratio_3h'] - feat['vol_ratio_12h']
    feat['vol_trend'] = vol.rolling(6).mean() / vol.rolling(24).mean()

    for w in [3, 6, 12, 24]:
        feat['range_ratio_' + str(w) + 'h'] = range_bar / range_bar.rolling(w).mean()

    feat['trend_bull'] = ((ema10 > ema20) & (ema20 > ema50)).astype(int)
    feat['trend_bear'] = ((ema10 < ema20) & (ema20 < ema50)).astype(int)
    feat['vol_regime'] = ret.rolling(12).std() / (ret.rolling(48).std() + 1e-10)

    return feat


def build_all():
    con = duckdb.connect(DB_DUCKDB, read_only=True)
    symbols = [r[0] for r in con.execute(
        "SELECT DISTINCT inst_id FROM klines WHERE bar='1H'"
    ).fetchall()]
    valid = []
    for s in symbols:
        cnt = con.execute(
            "SELECT COUNT(*) FROM klines WHERE inst_id='" + s + "' AND bar='1H'"
        ).fetchone()[0]
        if cnt > 500:
            valid.append(s)
    con.close()

    print('Building features for ' + str(len(valid)) + ' coins...')

    conn = sqlite3.connect(DB_FEATURE)
    conn.executescript(SCHEMA)

    total_rows = 0
    for idx, symbol in enumerate(valid):
        con = duckdb.connect(DB_DUCKDB, read_only=True)
        sql = "SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='" + symbol + "' AND bar='1H' ORDER BY ts"
        df = con.execute(sql).fetchdf()
        con.close()

        if len(df) < 100:
            continue

        df['ts'] = pd.to_datetime(df['ts'])
        feat = compute_features(df)
        feat['ts'] = df['ts'].astype(str)
        feat['symbol'] = symbol

        cols = ['ts', 'symbol'] + FEATURE_COLS
        for c in FEATURE_COLS:
            if c not in feat.columns:
                feat[c] = np.nan
        feat = feat[cols].replace([np.inf, -np.inf], np.nan)

        rows = []
        for _, row in feat.iterrows():
            r = [None if pd.isna(v) else v for v in row]
            rows.append(r)

        placeholders = ','.join(['?'] * len(cols))
        conn.executemany(
            "INSERT OR IGNORE INTO features_1h VALUES (" + placeholders + ")",
            rows
        )
        total_rows += len(rows)

        if (idx + 1) % 10 == 0:
            conn.commit()
            print('  [' + str(idx + 1) + '/' + str(len(valid)) + '] ' + str(total_rows) + ' rows')

    conn.commit()

    meta_rows = []
    for fname in FEATURE_COLS:
        cat = 'other'
        for prefix, c in [
            ('ret', 'price'), ('volatility', 'price'), ('dd', 'price'), ('gain', 'price'),
            ('green', 'price'), ('gap', 'price'), ('body', 'price'), ('upper', 'price'),
            ('lower', 'price'), ('range_pos', 'price'), ('range_ratio', 'price'),
            ('ema', 'trend'), ('rsi', 'trend'), ('streak', 'trend'), ('mom', 'trend'),
            ('vol_ratio', 'volume'), ('vol_z', 'volume'), ('vol_change', 'volume'),
            ('vol_accel', 'volume'), ('vol_trend', 'volume'),
            ('trend', 'regime'),
        ]:
            if fname.startswith(prefix):
                cat = c
                break
        meta_rows.append((fname, cat, fname))
    conn.executemany("INSERT OR IGNORE INTO feature_meta VALUES (?,?,?)", meta_rows)
    conn.commit()
    conn.close()

    db_size = Path(DB_FEATURE).stat().st_size / 1024 / 1024
    print('\nDone. ' + str(total_rows) + ' rows, ' + str(len(FEATURE_COLS)) + ' features, ' + str(round(db_size, 1)) + 'MB')


def query(symbol, features=None):
    conn = sqlite3.connect(DB_FEATURE)
    if features:
        cols = ', '.join(['ts'] + features)
        df = pd.read_sql("SELECT " + cols + " FROM features_1h WHERE symbol='" + symbol + "' ORDER BY ts", conn)
    else:
        df = pd.read_sql("SELECT * FROM features_1h WHERE symbol='" + symbol + "' ORDER BY ts", conn)
    conn.close()
    return df


def list_features(category=None):
    conn = sqlite3.connect(DB_FEATURE)
    if category:
        df = pd.read_sql("SELECT * FROM feature_meta WHERE category='" + category + "'", conn)
    else:
        df = pd.read_sql("SELECT * FROM feature_meta ORDER BY category, name", conn)
    conn.close()
    return df


SCHEMA = """
CREATE TABLE IF NOT EXISTS feature_meta (
    name TEXT PRIMARY KEY,
    category TEXT,
    description TEXT
);
CREATE TABLE IF NOT EXISTS features_1h (
    ts TEXT NOT NULL,
    symbol TEXT NOT NULL,
    ret_3h REAL, ret_6h REAL, ret_12h REAL, ret_24h REAL, ret_48h REAL,
    volatility_3h REAL, volatility_6h REAL, volatility_12h REAL, volatility_24h REAL, volatility_48h REAL,
    dd_6h REAL, dd_12h REAL, dd_24h REAL, dd_48h REAL,
    gain_6h REAL, gain_12h REAL, gain_24h REAL, gain_48h REAL,
    green_3h REAL, green_6h REAL, green_12h REAL, green_24h REAL, green_48h REAL,
    gap REAL, body_ratio REAL, body_dir REAL,
    upper_wick REAL, lower_wick REAL,
    range_pos_20 REAL, range_pos_50 REAL,
    ema_10_dist REAL, ema_20_dist REAL, ema_50_dist REAL,
    ema_10_20 REAL, ema_20_50 REAL, ema_10_50 REAL,
    ema20_slope REAL, ema50_slope REAL,
    rsi REAL, streak REAL,
    mom_3_12 REAL, mom_6_24 REAL, mom_12_48 REAL,
    vol_ratio_3h REAL, vol_ratio_6h REAL, vol_ratio_12h REAL, vol_ratio_24h REAL, vol_ratio_48h REAL,
    vol_z REAL, vol_change REAL, vol_accel REAL, vol_trend REAL,
    range_ratio_3h REAL, range_ratio_6h REAL, range_ratio_12h REAL, range_ratio_24h REAL,
    trend_bull INTEGER, trend_bear INTEGER, vol_regime REAL,
    PRIMARY KEY (ts, symbol)
);
CREATE INDEX IF NOT EXISTS idx_f1h_sym_ts ON features_1h(symbol, ts);
"""


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--build', action='store_true')
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--query', nargs='+', metavar='SYMBOL [FEATURES...]')
    args = parser.parse_args()

    if args.build:
        build_all()
    elif args.list:
        df = list_features()
        for _, r in df.iterrows():
            print('  ' + r['name'] + '  ' + r['category'])
        print('\nTotal: ' + str(len(df)) + ' features')
    elif args.query:
        symbol = args.query[0]
        feats = args.query[1:] if len(args.query) > 1 else None
        df = query(symbol, feats)
        print(symbol + ': ' + str(len(df)) + ' rows')
        print(df.tail(10).to_string(index=False))
    else:
        parser.print_help()
