"""
Fetch Binance Futures Long/Short Ratio & Taker Ratio
=====================================================
Fetches historical data from Binance Futures API.

Endpoints:
- /futures/data/globalLongShortAccountRatio
- /futures/data/topLongShortAccountRatio
- /futures/data/topLongShortPositionRatio
- /futures/data/takerlongshortRatio

Usage:
    python data/fetch_binance_ls_ratio.py
    python data/fetch_binance_ls_ratio.py --symbols BTCUSDT ETHUSDT
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import requests
import sqlite3
import pandas as pd
import time
import argparse
from datetime import datetime, timedelta

DB_PATH = 'D:/XNLH/data/binance_ls_ratio.db'
BASE_URL = 'https://fapi.binance.com'
PROXY = {'http': 'http://127.0.0.1:10808', 'https': 'http://127.0.0.1:10808'}

DEFAULT_SYMBOLS = ['BTCUSDT', 'ETHUSDT', 'HYPEUSDT', 'ZECUSDT', 'SOLUSDT']
PERIODS = ['1h', '4h', '1d']

ENDPOINTS = {
    'global_ls': '/futures/data/globalLongShortAccountRatio',
    'top_ls_account': '/futures/data/topLongShortAccountRatio',
    'top_ls_position': '/futures/data/topLongShortPositionRatio',
    'taker_ls': '/futures/data/takerlongshortRatio',
}


def init_db():
    """Initialize SQLite database."""
    conn = sqlite3.connect(DB_PATH)

    conn.execute('''
        CREATE TABLE IF NOT EXISTS global_ls (
            ts TEXT NOT NULL,
            symbol TEXT NOT NULL,
            period TEXT NOT NULL,
            ratio REAL,
            long_pct REAL,
            short_pct,
            long_account REAL,
            short_account REAL,
            PRIMARY KEY (ts, symbol, period)
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS top_ls_account (
            ts TEXT NOT NULL,
            symbol TEXT NOT NULL,
            period TEXT NOT NULL,
            ratio REAL,
            long_pct REAL,
            short_pct REAL,
            PRIMARY KEY (ts, symbol, period)
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS top_ls_position (
            ts TEXT NOT NULL,
            symbol TEXT NOT NULL,
            period TEXT NOT NULL,
            ratio REAL,
            long_pct REAL,
            short_pct REAL,
            PRIMARY KEY (ts, symbol, period)
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS taker_ls (
            ts TEXT NOT NULL,
            symbol TEXT NOT NULL,
            period TEXT NOT NULL,
            buy_vol REAL,
            sell_vol REAL,
            buy_ratio REAL,
            PRIMARY KEY (ts, symbol, period)
        )
    ''')

    for table in ['global_ls', 'top_ls_account', 'top_ls_position', 'taker_ls']:
        conn.execute(f'CREATE INDEX IF NOT EXISTS idx_{table}_ts ON {table}(ts)')
        conn.execute(f'CREATE INDEX IF NOT EXISTS idx_{table}_symbol ON {table}(symbol)')

    conn.commit()
    return conn


def fetch_endpoint(symbol, endpoint, period='1h', start_time=None, end_time=None, limit=1000):
    """Fetch data from Binance Futures API."""
    url = f'{BASE_URL}{endpoint}'
    params = {
        'symbol': symbol,
        'period': period,
        'limit': limit,
    }
    if start_time:
        params['startTime'] = int(start_time)
    if end_time:
        params['endTime'] = int(end_time)

    resp = requests.get(url, params=params, timeout=60, proxies=PROXY)
    if resp.status_code == 429:
        print('    Rate limited, waiting 60s...')
        time.sleep(60)
        resp = requests.get(url, params=params, timeout=60, proxies=PROXY)

    if resp.status_code != 200:
        return None

    return resp.json()


def fetch_all_history(symbol, endpoint, period='1h', start_date='2020-01-01'):
    """Fetch all historical data by paginating backwards with endTime."""
    all_data = []
    last_ts = None
    start_ts = pd.Timestamp(start_date).timestamp() * 1000

    while True:
        data = fetch_endpoint(symbol, endpoint, period,
                              end_time=last_ts, limit=1000)
        if not data:
            break

        all_data.extend(data)

        # Move backwards
        last_ts = data[-1]['timestamp'] - 1

        # Check if we've reached start date
        if data[-1]['timestamp'] < start_ts:
            break

        if len(data) < 100:  # Less than limit = end of data
            break

        time.sleep(0.1)

    # Filter by start date
    all_data = [d for d in all_data if d['timestamp'] >= start_ts]
    return all_data


def save_global_ls(conn, data, symbol, period):
    """Save global long/short ratio data."""
    if not data:
        return 0

    records = []
    for d in data:
        ts = pd.to_datetime(d['timestamp'], unit='ms').isoformat()
        ratio = float(d.get('longShortRatio', 0))
        long_pct = float(d.get('longAccount', 0))
        short_pct = float(d.get('shortAccount', 0))
        records.append((ts, symbol, period, ratio, long_pct, short_pct, None, None))

    conn.executemany('INSERT OR IGNORE INTO global_ls VALUES (?,?,?,?,?,?,?,?)', records)
    conn.commit()
    return len(records)


def save_top_ls(conn, data, symbol, period, table='top_ls_account'):
    """Save top trader long/short ratio data."""
    if not data:
        return 0

    records = []
    for d in data:
        ts = pd.to_datetime(d['timestamp'], unit='ms').isoformat()
        ratio = float(d.get('longShortRatio', 0))
        long_pct = float(d.get('longAccount', d.get('longPosition', 0)))
        short_pct = float(d.get('shortAccount', d.get('shortPosition', 0)))
        records.append((ts, symbol, period, ratio, long_pct, short_pct))

    conn.executemany(f'INSERT OR IGNORE INTO {table} VALUES (?,?,?,?,?,?)', records)
    conn.commit()
    return len(records)


def save_taker_ls(conn, data, symbol, period):
    """Save taker buy/sell ratio data."""
    if not data:
        return 0

    records = []
    for d in data:
        ts = pd.to_datetime(d['timestamp'], unit='ms').isoformat()
        buy_vol = float(d.get('buySellRatio', 0))
        sell_vol = float(d.get('sellVol', 0))
        buy_ratio = float(d.get('buyVol', 0))
        records.append((ts, symbol, period, buy_vol, sell_vol, buy_ratio))

    conn.executemany('INSERT OR IGNORE INTO taker_ls VALUES (?,?,?,?,?,?)', records)
    conn.commit()
    return len(records)


def main():
    parser = argparse.ArgumentParser(description='Fetch Binance LS Ratio Data')
    parser.add_argument('--symbols', nargs='+', default=DEFAULT_SYMBOLS)
    parser.add_argument('--period', default='1h', choices=['1h', '4h', '1d'])
    parser.add_argument('--start', default='2020-01-01', help='Start date')
    args = parser.parse_args()

    print('='*60)
    print('  Binance Long/Short Ratio Fetcher')
    print('='*60)
    print(f'  Symbols: {args.symbols}')
    print(f'  Period: {args.period}')
    print(f'  Start: {args.start}')

    conn = init_db()

    for symbol in args.symbols:
        print(f'\n  {symbol}:')

        # 1. Global LS
        print(f'    Global LS...', end=' ')
        data = fetch_all_history(symbol, ENDPOINTS['global_ls'], args.period, args.start)
        count = save_global_ls(conn, data, symbol, args.period)
        print(f'{count} records')

        # 2. Top LS Account
        print(f'    Top LS Account...', end=' ')
        data = fetch_all_history(symbol, ENDPOINTS['top_ls_account'], args.period, args.start)
        count = save_top_ls(conn, data, symbol, args.period, 'top_ls_account')
        print(f'{count} records')

        # 3. Top LS Position
        print(f'    Top LS Position...', end=' ')
        data = fetch_all_history(symbol, ENDPOINTS['top_ls_position'], args.period, args.start)
        count = save_top_ls(conn, data, symbol, args.period, 'top_ls_position')
        print(f'{count} records')

        # 4. Taker LS
        print(f'    Taker LS...', end=' ')
        data = fetch_all_history(symbol, ENDPOINTS['taker_ls'], args.period, args.start)
        count = save_taker_ls(conn, data, symbol, args.period)
        print(f'{count} records')

        time.sleep(1)

    # Summary
    print(f'\n{"="*60}')
    print(f'  Summary:')
    for table in ['global_ls', 'top_ls_account', 'top_ls_position', 'taker_ls']:
        count = pd.read_sql(f'SELECT COUNT(*) FROM {table}', conn).iloc[0, 0]
        print(f'  {table}: {count} records')
    print(f'{"="*60}')

    conn.close()


if __name__ == '__main__':
    main()
