"""
Binance Metrics Downloader — OI + 多空比 + Taker比
===================================================
从 Binance S3 免费下载 futures metrics 数据。

数据内容（每5分钟）：
- sum_open_interest: 总持仓量
- sum_open_interest_value: 总持仓价值(USD)
- sum_toptrader_long_short_ratio: 大户多空比
- sum_taker_long_short_vol_ratio: 主动买卖比

用法:
    python data/fetch_binance_metrics.py --symbol BTCUSDT --start 2022-01-01 --end 2024-12-31
    python data/fetch_binance_metrics.py --symbol BTCUSDT --days 365
"""

import sys
sys.stdout.reconfigure(encoding='utf-8')

import argparse
import urllib.request
import zipfile
import io
import sqlite3
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path('D:/XNLH/data/binance_metrics.db')
S3_BASE = 'https://s3-ap-northeast-1.amazonaws.com/data.binance.vision/data/futures/um/daily/metrics'


def download_day(symbol, date_str):
    """下载一天的 metrics 数据。"""
    url = f'{S3_BASE}/{symbol}/{symbol}-metrics-{date_str}.zip'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
        z = zipfile.ZipFile(io.BytesIO(data))
        files = z.namelist()
        if not files:
            return None
        with z.open(files[0]) as f:
            df = pd.read_csv(f)
        return df
    except Exception as e:
        return None


def init_db():
    """初始化数据库。"""
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute('''
        CREATE TABLE IF NOT EXISTS metrics_5m (
            ts TEXT,
            symbol TEXT,
            open_interest REAL,
            oi_value REAL,
            top_trader_ls_ratio REAL,
            taker_ls_ratio REAL,
            PRIMARY KEY (ts, symbol)
        )
    ''')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_metrics_ts ON metrics_5m(ts, symbol)')
    conn.commit()
    conn.close()


def save_metrics(df, symbol):
    """保存到数据库。"""
    conn = sqlite3.connect(str(DB_PATH))
    rows = []
    for _, r in df.iterrows():
        rows.append((
            r['create_time'],
            symbol,
            float(r.get('sum_open_interest', 0) or 0),
            float(r.get('sum_open_interest_value', 0) or 0),
            float(r.get('sum_toptrader_long_short_ratio', 0) or 0),
            float(r.get('sum_taker_long_short_vol_ratio', 0) or 0),
        ))
    conn.executemany('INSERT OR REPLACE INTO metrics_5m VALUES (?,?,?,?,?,?)', rows)
    conn.commit()
    conn.close()


def main():
    parser = argparse.ArgumentParser(description='Download Binance Metrics')
    parser.add_argument('--symbol', default='BTCUSDT')
    parser.add_argument('--start', default=None)
    parser.add_argument('--end', default=None)
    parser.add_argument('--days', type=int, default=30)
    args = parser.parse_args()

    init_db()

    if args.start:
        start = datetime.strptime(args.start, '%Y-%m-%d')
    else:
        start = datetime.now() - timedelta(days=args.days)

    if args.end:
        end = datetime.strptime(args.end, '%Y-%m-%d')
    else:
        end = datetime.now() - timedelta(days=1)

    symbol = args.symbol
    current = start
    downloaded = 0
    failed = 0

    print(f'Downloading {symbol} metrics from {start.date()} to {end.date()}')
    print(f'Saving to: {DB_PATH}')

    while current <= end:
        date_str = current.strftime('%Y-%m-%d')
        print(f'  {date_str}...', end=' ')

        df = download_day(symbol, date_str)
        if df is not None and len(df) > 0:
            save_metrics(df, symbol)
            print(f'OK ({len(df)} rows)')
            downloaded += 1
        else:
            print('SKIP')
            failed += 1

        current += timedelta(days=1)

    print(f'\nDone: {downloaded} days downloaded, {failed} failed')

    conn = sqlite3.connect(str(DB_PATH))
    cnt = conn.execute('SELECT COUNT(*) FROM metrics_5m WHERE symbol=?', (symbol,)).fetchone()[0]
    conn.close()
    print(f'Total records for {symbol}: {cnt}')


if __name__ == '__main__':
    main()
