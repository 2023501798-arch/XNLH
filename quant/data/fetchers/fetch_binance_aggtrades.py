"""
Binance aggTrades Downloader — Taker Flow 数据
================================================
从 Binance S3 免费下载逐笔成交，聚合成小时频 Delta/CVD。

用法:
    python data/fetch_binance_aggtrades.py --symbol BTCUSDT --start 2024-01-01 --end 2024-01-31
    python data/fetch_binance_aggtrades.py --symbol BTCUSDT --days 365
"""

import sys
sys.stdout.reconfigure(encoding='utf-8')

import argparse
import urllib.request
import zipfile
import io
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path('D:/XNLH/data/binance_aggtrades.db')
S3_BASE = 'https://s3-ap-northeast-1.amazonaws.com/data.binance.vision/data/futures/um/daily/aggTrades'


def download_day(symbol, date_str):
    """下载一天的 aggTrades 数据。"""
    url = f'{S3_BASE}/{symbol}/{symbol}-aggTrades-{date_str}.zip'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
        z = zipfile.ZipFile(io.BytesIO(data))
        files = z.namelist()
        if not files:
            return None
        with z.open(files[0]) as f:
            df = pd.read_csv(f, header=None, names=[
                'agg_trade_id', 'price', 'quantity', 'first_trade_id',
                'last_trade_id', 'transact_time', 'is_buyer_maker'
            ], skiprows=1, low_memory=False)
        return df
    except Exception as e:
        return None


def aggregate_hourly(df):
    """将逐笔成交聚合成小时频 Delta/CVD。"""
    # Parse
    df['price'] = pd.to_numeric(df['price'], errors='coerce')
    df['quantity'] = pd.to_numeric(df['quantity'], errors='coerce')
    df['transact_time'] = pd.to_numeric(df['transact_time'], errors='coerce')
    df['is_buyer_maker'] = df['is_buyer_maker'].astype(str).str.lower()

    df = df.dropna(subset=['price', 'quantity', 'transact_time'])
    df['ts'] = pd.to_datetime(df['transact_time'], unit='ms')
    df['hour'] = df['ts'].dt.floor('h')

    # Taker Buy = is_buyer_maker == false
    df['taker_buy'] = np.where(df['is_buyer_maker'] == 'false', df['quantity'], 0)
    df['taker_sell'] = np.where(df['is_buyer_maker'] == 'true', df['quantity'], 0)
    df['delta'] = df['taker_buy'] - df['taker_sell']

    # Aggregate by hour
    agg = df.groupby('hour').agg(
        trades=('agg_trade_id', 'count'),
        volume=('quantity', 'sum'),
        taker_buy=('taker_buy', 'sum'),
        taker_sell=('taker_sell', 'sum'),
        delta=('delta', 'sum'),
        vwap=('price', lambda x: np.average(x, weights=df.loc[x.index, 'quantity'])),
    ).reset_index()

    # CVD (cumulative delta)
    agg['cvd'] = agg['delta'].cumsum()

    # Buy ratio
    agg['buy_ratio'] = agg['taker_buy'] / (agg['volume'] + 1e-10)

    return agg


def init_db():
    """初始化数据库。"""
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute('''
        CREATE TABLE IF NOT EXISTS aggtrades_hourly (
            ts TEXT,
            symbol TEXT,
            trades INTEGER,
            volume REAL,
            taker_buy REAL,
            taker_sell REAL,
            delta REAL,
            cvd REAL,
            buy_ratio REAL,
            vwap REAL,
            PRIMARY KEY (ts, symbol)
        )
    ''')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_agg_ts ON aggtrades_hourly(ts, symbol)')
    conn.commit()
    conn.close()


def save_hourly(agg, symbol):
    """保存到数据库。"""
    conn = sqlite3.connect(str(DB_PATH))
    for _, row in agg.iterrows():
        conn.execute('''
            INSERT OR REPLACE INTO aggtrades_hourly VALUES (?,?,?,?,?,?,?,?,?,?)
        ''', (
            row['hour'].strftime('%Y-%m-%d %H:%M:%S'),
            symbol,
            int(row['trades']),
            float(row['volume']),
            float(row['taker_buy']),
            float(row['taker_sell']),
            float(row['delta']),
            float(row['cvd']),
            float(row['buy_ratio']),
            float(row['vwap']),
        ))
    conn.commit()
    conn.close()


def main():
    parser = argparse.ArgumentParser(description='Download Binance aggTrades')
    parser.add_argument('--symbol', default='BTCUSDT', help='Symbol (default: BTCUSDT)')
    parser.add_argument('--start', default=None, help='Start date (YYYY-MM-DD)')
    parser.add_argument('--end', default=None, help='End date (YYYY-MM-DD)')
    parser.add_argument('--days', type=int, default=30, help='Days to download (default: 30)')
    args = parser.parse_args()

    init_db()

    # Determine date range
    if args.start:
        start = datetime.strptime(args.start, '%Y-%m-%d')
    else:
        start = datetime.now() - timedelta(days=args.days)

    if args.end:
        end = datetime.strptime(args.end, '%Y-%m-%d')
    else:
        end = datetime.now() - timedelta(days=1)  # Yesterday

    symbol = args.symbol
    current = start
    downloaded = 0
    failed = 0

    print(f'Downloading {symbol} aggTrades from {start.date()} to {end.date()}')
    print(f'Saving to: {DB_PATH}')

    while current <= end:
        date_str = current.strftime('%Y-%m-%d')
        print(f'  {date_str}...', end=' ')

        df = download_day(symbol, date_str)
        if df is not None and len(df) > 0:
            agg = aggregate_hourly(df)
            save_hourly(agg, symbol)
            print(f'OK ({len(df)} trades -> {len(agg)} hours)')
            downloaded += 1
        else:
            print('SKIP')
            failed += 1

        current += timedelta(days=1)

    print(f'\nDone: {downloaded} days downloaded, {failed} failed')

    # Verify
    conn = sqlite3.connect(str(DB_PATH))
    cnt = conn.execute('SELECT COUNT(*) FROM aggtrades_hourly WHERE symbol=?', (symbol,)).fetchone()[0]
    conn.close()
    print(f'Total hourly records for {symbol}: {cnt}')


if __name__ == '__main__':
    main()
