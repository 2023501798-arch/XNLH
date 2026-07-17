"""
Live Feature Engine — Alpha Operating System
=============================================
Computes factors from live data every hour.
Factor: oi_val_chg_24h (OI value 24h change)

Usage:
    python alpha_os/live_feature.py              # Single compute
    python alpha_os/live_feature.py --live       # Continuous mode
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from scipy import stats
from datetime import datetime

DB_PATH = 'D:/XNLH/data/alpha_os.db'
SYMBOLS = ['BTC', 'ETH', 'HYPE', 'ZEC']


def compute_features(conn, symbol):
    """
    Compute all features for a symbol.

    Returns: dict with latest feature values, or None
    """
    # Load OI data
    oi = pd.read_sql(f'''
        SELECT ts, oi_value FROM open_interest
        WHERE symbol="{symbol}" ORDER BY ts
    ''', conn)

    if len(oi) < 200:
        return None

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts').sort_index()

    # Load price data
    price = pd.read_sql(f'''
        SELECT ts, close FROM ohlc_1h
        WHERE symbol="{symbol}" ORDER BY ts
    ''', conn)

    if len(price) < 200:
        return None

    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts').sort_index()

    # Merge
    merged = oi.join(price, how='inner')
    if len(merged) < 200:
        return None

    # Compute factors
    merged['oi_val_chg_6h'] = merged['oi_value'].pct_change(6)
    merged['oi_val_chg_24h'] = merged['oi_value'].pct_change(24)
    merged['oi_chg_6h'] = merged['oi_value'].pct_change(6)  # Same as oi_val_chg for now
    merged['fwd_6h'] = merged['close'].pct_change(6).shift(-6)
    merged['fwd_24h'] = merged['close'].pct_change(24).shift(-24)

    # Latest values
    latest = merged.iloc[-1]

    # Rolling IC (past 168h)
    lookback = 168
    if len(merged) > lookback + 24:
        window = merged.iloc[-lookback-24:-24]  # Past data, not including recent
        factor_vals = window['oi_val_chg_24h'].dropna()
        fwd_vals = window['fwd_6h'].dropna()
        common = factor_vals.index.intersection(fwd_vals.index)
        if len(common) > 50:
            ic, p = stats.spearmanr(factor_vals[common], fwd_vals[common])
        else:
            ic, p = 0, 1
    else:
        ic, p = 0, 1

    # Rolling IC with past returns (for IC weighting)
    past_ret = merged['close'].pct_change(6)
    ic_past, _ = stats.spearmanr(
        merged['oi_val_chg_24h'].iloc[-lookback:].dropna(),
        past_ret.iloc[-lookback:].dropna()
    ) if len(merged) > lookback else (0, 1)

    # Percentile position
    window = merged['oi_val_chg_24h'].iloc[-lookback:].dropna()
    if len(window) > 30:
        current_val = latest['oi_val_chg_24h']
        p_rank = (window < current_val).mean()
    else:
        p_rank = 0.5

    return {
        'symbol': symbol,
        'timestamp': str(latest.name),
        'close': latest['close'],
        'oi_value': latest['oi_value'],
        'oi_val_chg_24h': latest['oi_val_chg_24h'],
        'oi_val_chg_6h': latest['oi_val_chg_6h'],
        'ic_24h': ic,
        'ic_p': p,
        'ic_past': ic_past,
        'percentile_rank': p_rank,
        'data_points': len(merged),
    }


def compute_all_features(conn):
    """Compute features for all symbols."""
    results = {}
    for symbol in SYMBOLS:
        feat = compute_features(conn, symbol)
        if feat:
            results[symbol] = feat
    return results


def save_features(conn, features):
    """Save feature snapshot to database."""
    conn.execute('''
        CREATE TABLE IF NOT EXISTS feature_snapshots (
            ts TEXT, symbol TEXT,
            oi_val_chg_24h REAL, oi_val_chg_6h REAL,
            ic_24h REAL, ic_p REAL, ic_past REAL,
            percentile_rank REAL, close REAL, oi_value REAL,
            PRIMARY KEY (ts, symbol)
        )
    ''')

    ts = datetime.now().isoformat()
    for symbol, feat in features.items():
        conn.execute('''
            INSERT OR REPLACE INTO feature_snapshots VALUES (?,?,?,?,?,?,?,?,?,?)
        ''', (
            ts, symbol,
            feat['oi_val_chg_24h'], feat['oi_val_chg_6h'],
            feat['ic_24h'], feat['ic_p'], feat['ic_past'],
            feat['percentile_rank'], feat['close'], feat['oi_value'],
        ))
    conn.commit()


def print_features(features):
    """Print feature summary."""
    print(f'\n{"="*70}')
    print(f'  Live Features — {datetime.now().strftime("%Y-%m-%d %H:%M")}')
    print(f'{"="*70}')

    print(f'\n  {"Symbol":<6} {"Close":>10} {"OI_Value":>15} {"OI_Chg_24h":>12} {"IC_24h":>8} {"Pctile":>8} {"Data":>6}')
    print(f'  {"-"*70}')

    for symbol in SYMBOLS:
        if symbol in features:
            f = features[symbol]
            print(f'  {symbol:<6} {f["close"]:>10.2f} {f["oi_value"]:>15.0f} {f["oi_val_chg_24h"]:>+12.4f} {f["ic_24h"]:>+8.4f} {f["percentile_rank"]:>7.1%} {f["data_points"]:>6}')


# ============================================================
#  CLI
# ============================================================

if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Alpha OS - Live Features')
    parser.add_argument('--live', action='store_true', help='Continuous mode')
    parser.add_argument('--interval', type=int, default=3600, help='Update interval (seconds)')
    args = parser.parse_args()

    conn = sqlite3.connect(DB_PATH)

    if args.live:
        print(f'Starting live feature engine (interval={args.interval}s)')
        print('Press Ctrl+C to stop\n')

        import time
        while True:
            try:
                features = compute_all_features(conn)
                save_features(conn, features)
                print_features(features)
                time.sleep(args.interval)
            except KeyboardInterrupt:
                print('\nStopped.')
                break
    else:
        features = compute_all_features(conn)
        save_features(conn, features)
        print_features(features)

    conn.close()
