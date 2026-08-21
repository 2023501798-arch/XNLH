# -*- coding: utf-8 -*-
"""
100 标的宏观宇宙并发高速抓取引擎 (Concurrent US 100 Ingestion Engine)
====================================================================
使用多线程并发拉取 100 只核心标的 2 年 1H 与 4 年 1D 数据:
目标库: d:/XNLH/data/us_market_100_universe.db
"""

import os
import sys
import json
import time
import sqlite3
import requests
import pandas as pd
import numpy as np
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36'
}

def init_db():
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS us_ohlcv_1h (
            ts TEXT NOT NULL,
            ticker TEXT NOT NULL,
            open REAL NOT NULL,
            high REAL NOT NULL,
            low REAL NOT NULL,
            close REAL NOT NULL,
            volume REAL NOT NULL,
            PRIMARY KEY (ticker, ts)
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS us_ohlcv_1d (
            date TEXT NOT NULL,
            ticker TEXT NOT NULL,
            open REAL NOT NULL,
            high REAL NOT NULL,
            low REAL NOT NULL,
            close REAL NOT NULL,
            volume REAL NOT NULL,
            PRIMARY KEY (ticker, date)
        )
    """)
    con.commit()
    con.close()

def fetch_single_ticker(ticker, range_str='730d', interval='1h'):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range={range_str}&interval={interval}"
    try:
        r = requests.get(url, headers=HEADERS, timeout=10)
        if r.status_code != 200:
            return ticker, interval, None
        data = r.json()
        res = data['chart']['result'][0]
        timestamps = res.get('timestamp', [])
        if not timestamps:
            return ticker, interval, None
        quote = res['indicators']['quote'][0]
        
        df = pd.DataFrame({
            'ts': pd.to_datetime(timestamps, unit='s', utc=True),
            'open': quote.get('open'),
            'high': quote.get('high'),
            'low': quote.get('low'),
            'close': quote.get('close'),
            'volume': quote.get('volume')
        })
        df.dropna(subset=['close'], inplace=True)
        df['ticker'] = ticker
        return ticker, interval, df
    except Exception as e:
        return ticker, interval, None

def ingest_100_universe_concurrent():
    init_db()
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)
        
    all_tickers = []
    for s_id, s_data in tax['sectors'].items():
        all_tickers.extend(s_data['tickers'])
    all_tickers = sorted(list(set(all_tickers)))
    
    print("=" * 100)
    print(f"       CONCURRENT INGESTION: 100-ASSET UNIVERSE ({len(all_tickers)} TICKERS)")
    print("=" * 100)
    
    con = sqlite3.connect(DB_PATH)
    
    # 1. 并发抓取 1H K 线 (过去 2 年)
    print("\n[Step 1/2] Fetching 1H Bars (730 Days) via 10 Threads...")
    records_1h = []
    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(fetch_single_ticker, t, '730d', '1h') for t in all_tickers]
        for f in as_completed(futures):
            t, interval, df = f.result()
            if df is not None and not df.empty:
                df['ts'] = df['ts'].dt.strftime('%Y-%m-%d %H:%M:%S')
                df.drop_duplicates(subset=['ticker', 'ts'], inplace=True)
                for _, row in df.iterrows():
                    records_1h.append((row['ts'], row['ticker'], float(row['open']), float(row['high']), float(row['low']), float(row['close']), float(row['volume'] or 0)))
                print(f"  * [1H OK] {t:<6s}: {len(df):>5d} bars")
            else:
                print(f"  * [1H FAIL] {t:<6s}")
                
    con.executemany("INSERT OR REPLACE INTO us_ohlcv_1h VALUES (?, ?, ?, ?, ?, ?, ?)", records_1h)
    con.commit()
    print(f"\nSaved {len(records_1h)} 1H bars to {DB_PATH}")

    # 2. 并发抓取 1D 日线 (过去 4 年, 1200 天)
    print("\n[Step 2/2] Fetching 1D Daily Bars (1200 Days) via 10 Threads...")
    records_1d = []
    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(fetch_single_ticker, t, '1200d', '1d') for t in all_tickers]
        for f in as_completed(futures):
            t, interval, df = f.result()
            if df is not None and not df.empty:
                df['date'] = df['ts'].dt.strftime('%Y-%m-%d')
                df.drop_duplicates(subset=['ticker', 'date'], inplace=True)
                for _, row in df.iterrows():
                    records_1d.append((row['date'], row['ticker'], float(row['open']), float(row['high']), float(row['low']), float(row['close']), float(row['volume'] or 0)))
                print(f"  * [1D OK] {t:<6s}: {len(df):>5d} daily bars")
            else:
                print(f"  * [1D FAIL] {t:<6s}")
                
    con.executemany("INSERT OR REPLACE INTO us_ohlcv_1d VALUES (?, ?, ?, ?, ?, ?, ?)", records_1d)
    con.commit()
    print(f"\nSaved {len(records_1d)} daily bars to {DB_PATH}")
    
    con.close()
    print("\n" + "=" * 100)
    print("           100-ASSET UNIVERSE INGESTION 100% COMPLETE!")
    print("=" * 100)

if __name__ == '__main__':
    ingest_100_universe_concurrent()
