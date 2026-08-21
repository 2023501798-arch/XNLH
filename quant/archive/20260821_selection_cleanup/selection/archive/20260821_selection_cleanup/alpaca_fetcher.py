"""
Alpaca Fetcher — 拉美股日线/小时线数据到 SQLite
================================================
免费档: IEX 数据源, 日线追溯约 1.5 年, 1H 追溯约 2-3 个月
策略: 先拉日线做 Walk-Forward OOS 验证 (1H 数据太短)
"""
import os
import sys
import sqlite3
import time
from datetime import datetime, timedelta
import pandas as pd

from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame

API_KEY = 'PKC7TAYYR66U2E6F6NU4GMQNVH'
SECRET_KEY = '6KnduB8MKbcFhnNVMd52yBwH5gawZLQhv4VPQBxbLbRk'

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'selection', 'us_equities.db')

# 标的映射 (Binance name -> Yahoo/Alpaca ticker)
SYMBOLS = {
    # 美股
    'SNDK': 'SNDK',
    'SPCX': 'SPCX',
    'SOXL': 'SOXL',
    'MRVL': 'MRVL',
    'AAOI': 'AAOI',
    'MUU': 'MU',       # Micron
    'EWY': 'EWY',
    'SNXX': 'SNXX',
    # 韩股 - Alpaca 不支持韩国股票, 用 005930.KS 等需要在 Yahoo 拉
    # 暂时只拉美股
}

client = StockHistoricalDataClient(API_KEY, SECRET_KEY)


def fetch_daily(symbol, ticker):
    """拉日线数据"""
    req = StockBarsRequest(
        symbol_or_symbols=[ticker],
        timeframe=TimeFrame.Day,
        start=datetime(2022, 1, 1),
        end=datetime(2026, 12, 31),
        feed='iex',
    )
    bars = client.get_stock_bars(req)
    df = bars.df.reset_index()
    df = df.rename(columns={'timestamp': 'ts'})
    # 统一列名
    df = df[['symbol', 'ts', 'open', 'high', 'low', 'close', 'volume']]
    df['symbol'] = symbol  # 用我们的名字
    return df


def fetch_hourly(symbol, ticker):
    """拉 1H 数据"""
    req = StockBarsRequest(
        symbol_or_symbols=[ticker],
        timeframe=TimeFrame.Hour,
        start=datetime(2026, 1, 1),
        end=datetime(2026, 12, 31),
        feed='iex',
    )
    bars = client.get_stock_bars(req)
    df = bars.df.reset_index()
    df = df.rename(columns={'timestamp': 'ts'})
    df = df[['symbol', 'ts', 'open', 'high', 'low', 'close', 'volume']]
    df['symbol'] = symbol
    return df


def save_to_db(df, table_name='ohlcv_1d'):
    """保存到 SQLite"""
    conn = sqlite3.connect(DB_PATH)
    df.to_sql(table_name, conn, if_exists='append', index=False)
    conn.close()


def main():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

    print("=" * 70)
    print("  Alpaca Fetcher — US Equities Daily + Hourly")
    print("=" * 70)

    for name, ticker in SYMBOLS.items():
        print(f"\n--- {name} ({ticker}) ---")

        # 日线
        try:
            df_d = fetch_daily(name, ticker)
            if len(df_d) > 0:
                save_to_db(df_d, 'ohlcv_1d')
                print(f"  Daily:   {len(df_d):5d} rows, {df_d['ts'].iloc[0]} -> {df_d['ts'].iloc[-1]}")
            else:
                print(f"  Daily:   0 rows")
        except Exception as e:
            print(f"  Daily:   ERROR: {e}")
        time.sleep(1)

        # 1H
        try:
            df_h = fetch_hourly(name, ticker)
            if len(df_h) > 0:
                save_to_db(df_h, 'ohlcv_1h')
                print(f"  Hourly:  {len(df_h):5d} rows, {df_h['ts'].iloc[0]} -> {df_h['ts'].iloc[-1]}")
            else:
                print(f"  Hourly:  0 rows")
        except Exception as e:
            print(f"  Hourly:  ERROR: {e}")
        time.sleep(1)

    # 汇总
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    print(f"\n{'='*70}")
    print(f"  Database Summary: {DB_PATH}")
    print(f"{'='*70}")

    c.execute("SELECT symbol, COUNT(*) as bars, MIN(ts), MAX(ts) FROM ohlcv_1d GROUP BY symbol ORDER BY symbol")
    print(f"\n  Daily (ohlcv_1d):")
    for row in c.fetchall():
        days = row[1]
        print(f"    {row[0]:12s}  {days:5d} bars  {str(row[2])[:10]} -> {str(row[3])[:10]}")

    try:
        c.execute("SELECT symbol, COUNT(*) as bars, MIN(ts), MAX(ts) FROM ohlcv_1h GROUP BY symbol ORDER BY symbol")
        print(f"\n  Hourly (ohlcv_1h):")
        for row in c.fetchall():
            print(f"    {row[0]:12s}  {row[1]:5d} bars  {str(row[2])[:19]} -> {str(row[3])[:19]}")
    except:
        print(f"\n  Hourly: no table")

    conn.close()
    print(f"\n  [OK] Done")


if __name__ == '__main__':
    main()
