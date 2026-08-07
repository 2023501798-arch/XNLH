"""
Fetch Binance Liquidation Orders from data.binance.vision
==========================================================
Downloads historical liquidation data for all symbols.

Usage:
    python data/fetch_binance_liquidation.py
    python data/fetch_binance_liquidation.py --symbols BTCUSDT ETHUSDT
    python data/fetch_binance_liquidation.py --start 2024-01 --end 2026-07
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import requests
import zipfile
import io
import os
import sqlite3
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path
import argparse
import time

DB_PATH = 'D:/XNLH/data/binance_liquidation.db'
BASE_URL = 'https://data.binance.vision'
DATA_DIR = Path('D:/XNLH/data/liquidation_cache')

DEFAULT_SYMBOLS = ['BTCUSDT', 'ETHUSDT', 'HYPEUSDT', 'ZECUSDT', 'SOLUSDT']


def get_available_months(symbol, data_type='um'):
    """List available monthly liquidation files for a symbol."""
    url = f'{BASE_URL}?prefix=data/futures/{data_type}/monthly/liquidationSnapshot/{symbol}/'
    resp = requests.get(url, timeout=30)
    if resp.status_code != 200:
        return []

    # Parse XML response
    import xml.etree.ElementTree as ET
    root = ET.fromstring(resp.text)
    ns = {'s3': 'http://s3.amazonaws.com/doc/2006-03-01/'}

    months = []
    for content in root.findall('.//s3:Key', ns):
        key = content.text
        if key.endswith('.zip'):
            # Extract YYYY-MM from filename
            parts = key.split('-')
            if len(parts) >= 3:
                year_month = f'{parts[-3]}-{parts[-2].zfill(2)}'
                months.append({'key': key, 'year_month': year_month})

    return months


def download_and_extract(key):
    """Download and extract a zip file from data.binance.vision."""
    url = f'{BASE_URL}/{key}'
    resp = requests.get(url, timeout=120)
    if resp.status_code != 200:
        return None

    z = zipfile.ZipFile(io.BytesIO(resp.content))
    csv_files = [f for f in z.namelist() if f.endswith('.csv')]
    if not csv_files:
        return None

    # Read first CSV
    with z.open(csv_files[0]) as f:
        df = pd.read_csv(f, header=None)

    return df


def init_db():
    """Initialize SQLite database."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute('''
        CREATE TABLE IF NOT EXISTS liquidations (
            ts TEXT NOT NULL,
            symbol TEXT NOT NULL,
            side TEXT,
            order_type TEXT,
            price REAL,
            quantity REAL,
            avg_price REAL,
            status TEXT,
            PRIMARY KEY (ts, symbol, side, price)
        )
    ''')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_liquidations_ts ON liquidations(ts)')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_liquidations_symbol ON liquidations(symbol)')
    conn.commit()
    return conn


def save_to_db(conn, df, symbol):
    """Save liquidation data to database."""
    if df is None or df.empty:
        return 0

    # Column mapping based on Binance liquidation format
    # time, symbol, side, orderType, timeInForce, origQty, price, avgPrice, status, lastFilledQty, accumulatedQty
    if len(df.columns) >= 8:
        records = []
        for _, row in df.iterrows():
            try:
                ts = pd.to_datetime(row.iloc[0], unit='ms').isoformat()
                sym = str(row.iloc[1]) if len(df.columns) > 1 else symbol
                side = str(row.iloc[2]) if len(df.columns) > 2 else ''
                order_type = str(row.iloc[3]) if len(df.columns) > 3 else ''
                price = float(row.iloc[5]) if len(df.columns) > 5 else 0
                qty = float(row.iloc[6]) if len(df.columns) > 6 else 0
                avg_price = float(row.iloc[7]) if len(df.columns) > 7 else 0
                status = str(row.iloc[8]) if len(df.columns) > 8 else ''
                records.append((ts, sym, side, order_type, price, qty, avg_price, status))
            except:
                continue

        if records:
            conn.executemany(
                'INSERT OR IGNORE INTO liquidations VALUES (?,?,?,?,?,?,?,?)',
                records
            )
            conn.commit()
            return len(records)

    return 0


def fetch_symbol(conn, symbol, start_month=None, end_month=None):
    """Fetch all available liquidation data for a symbol."""
    print(f'\n  {symbol}:')

    months = get_available_months(symbol)
    if not months:
        print(f'    No data available')
        return 0

    # Filter by date range
    if start_month:
        months = [m for m in months if m['year_month'] >= start_month]
    if end_month:
        months = [m for m in months if m['year_month'] <= end_month]

    print(f'    {len(months)} months available')

    total = 0
    for m in months:
        # Check if already downloaded
        existing = pd.read_sql(
            f"SELECT COUNT(*) FROM liquidations WHERE symbol='{symbol}' AND ts LIKE '{m[\"year_month\"]}%'",
            conn
        ).iloc[0, 0]

        if existing > 0:
            print(f'    {m["year_month"]}: already have {existing} records, skipping')
            continue

        print(f'    {m["year_month"]}: downloading...', end=' ')
        df = download_and_extract(m['key'])
        count = save_to_db(conn, df, symbol)
        total += count
        print(f'{count} records')

        time.sleep(0.5)  # Rate limit

    return total


def main():
    parser = argparse.ArgumentParser(description='Fetch Binance Liquidation Data')
    parser.add_argument('--symbols', nargs='+', default=DEFAULT_SYMBOLS)
    parser.add_argument('--start', help='Start month (YYYY-MM)')
    parser.add_argument('--end', help='End month (YYYY-MM)')
    args = parser.parse_args()

    print('='*60)
    print('  Binance Liquidation Data Fetcher')
    print('='*60)

    conn = init_db()

    total = 0
    for symbol in args.symbols:
        count = fetch_symbol(conn, symbol, args.start, args.end)
        total += count

    # Summary
    print(f'\n{"="*60}')
    print(f'  Total: {total} new records')
    for symbol in args.symbols:
        count = pd.read_sql(f"SELECT COUNT(*) FROM liquidations WHERE symbol='{symbol}'", conn).iloc[0, 0]
        print(f'  {symbol}: {count} total records')
    print(f'{"="*60}')

    conn.close()


if __name__ == '__main__':
    main()
