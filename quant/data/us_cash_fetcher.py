# -*- coding: utf-8 -*-
"""
美股底层正股与行业 ETF 真实市场数据抓取引擎
=============================================
数据源: 开放金融现货 REST 接口 (Yahoo Finance / Stooq)
落盘目标: d:/XNLH/data/us_cash_market_2y.db
涵盖标的: SOXX, QQQ, SPY, GLD, SLV, USO, WDC, NVDA, MRVL, MU, AAOI, EWY, KORU, TSLA, MSTR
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

DB_PATH = 'd:/XNLH/data/us_cash_market_2y.db'
TAXONOMY_PATH = 'd:/XNLH/quant/data/universe_taxonomy.json'

TARGET_US_TICKERS = [
    'SOXX', 'QQQ', 'SPY', 'GLD', 'SLV', 'USO',
    'SOXL', 'SOXS', 'WDC', 'NVDA', 'MRVL', 'MU',
    'AAOI', 'AXTI', 'INTC', 'EWY', 'KORU', 'TSLA', 'MSTR'
]

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
}

def init_db():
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

def fetch_ticker_data(ticker, range_str='730d', interval='1h'):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range={range_str}&interval={interval}"
    try:
        r = requests.get(url, headers=HEADERS, timeout=8)
        if r.status_code != 200:
            return None
        data = r.json()
        res = data['chart']['result'][0]
        timestamps = res.get('timestamp', [])
        if not timestamps:
            return None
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
        return df
    except Exception as e:
        print(f"  [ERROR] {ticker} ({interval}): {e}")
        return None

def ingest_all_us_cash_data():
    init_db()
    con = sqlite3.connect(DB_PATH)
    
    print("=" * 90)
    print(f"   INGESTING 2-YEAR US CASH MARKET DATA FOR {len(TARGET_US_TICKERS)} TICKERS INTO {DB_PATH}")
    print("=" * 90)
    
    for idx, ticker in enumerate(TARGET_US_TICKERS, 1):
        # 1. 抓取 1H K 线 (过去 2 年, 730 天)
        df_1h = fetch_ticker_data(ticker, range_str='730d', interval='1h')
        if df_1h is not None and not df_1h.empty:
            df_1h['ts'] = df_1h['ts'].dt.strftime('%Y-%m-%d %H:%M:%S')
            df_1h.drop_duplicates(subset=['ticker', 'ts'], inplace=True)
            df_1h.to_sql('us_ohlcv_1h', con, if_exists='append', index=False)
            print(f"  [{idx:02d}/{len(TARGET_US_TICKERS):02d}] {ticker:<6s} 1H: {len(df_1h):>5d} bars ({df_1h['ts'].min()[:10]} to {df_1h['ts'].max()[:10]})")
        else:
            print(f"  [{idx:02d}/{len(TARGET_US_TICKERS):02d}] {ticker:<6s} 1H: FAILED")
            
        # 2. 抓取 1D 日线 (过去 3 年, 1100 天)
        df_1d = fetch_ticker_data(ticker, range_str='1100d', interval='1d')
        if df_1d is not None and not df_1d.empty:
            df_1d['date'] = df_1d['ts'].dt.strftime('%Y-%m-%d')
            df_1d.drop_duplicates(subset=['ticker', 'date'], inplace=True)
            df_1d[['date', 'ticker', 'open', 'high', 'low', 'close', 'volume']].to_sql('us_ohlcv_1d', con, if_exists='append', index=False)
            
        time.sleep(0.15)
        
    con.commit()
    con.close()
    print("\n[SUCCESS] US CASH DATA INGESTION COMPLETE!")

if __name__ == '__main__':
    ingest_all_us_cash_data()
