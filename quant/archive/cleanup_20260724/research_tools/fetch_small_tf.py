"""
下载BTC/ETH小级别OHLCV数据
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')

import ccxt
import pandas as pd
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path


DB_PATH = Path('D:/XNLH/data/clean_data.db')
PROXY = 'http://127.0.0.1:7892'

SYMBOLS = {
    'BTC': 'BTC/USDT:USDT',
    'ETH': 'ETH/USDT:USDT',
}

TIMEFRAMES = {
    '1m': '1m',
    '5m': '5m',
    '15m': '15m',
}

# OKX API: 每次最多 300 根 K 线
BATCH_SIZE = 300
DELAY_SEC = 0.3


def create_exchange():
    return ccxt.okx({
        'enableRateLimit': True,
        'proxies': {'http': PROXY, 'https': PROXY},
    })


def fetch_candles(ex, symbol, timeframe, since_ms, until_ms):
    """获取指定时间范围的K线数据"""
    all_candles = []
    cursor = since_ms

    while cursor < until_ms:
        try:
            candles = ex.fetch_ohlcv(symbol, timeframe, since=cursor, limit=BATCH_SIZE)
            if not candles:
                break

            # 过滤到目标时间范围
            candles = [c for c in candles if c[0] <= until_ms]
            all_candles.extend(candles)

            if len(candles) == 0:
                break

            cursor = candles[-1][0] + 1
            time.sleep(DELAY_SEC)

            # 进度
            newest = pd.to_datetime(candles[-1][0], unit='ms')
            print(f'\r  {timeframe}: {len(all_candles)} candles, newest={newest.strftime("%Y-%m-%d %H:%M")}', end='', flush=True)

        except Exception as e:
            print(f'\n  Error: {e}')
            time.sleep(1)
            continue

    print()
    return all_candles


def save_to_db(df, symbol, timeframe):
    """保存到数据库"""
    table_name = f'ohlc_{timeframe}'

    con = sqlite3.connect(DB_PATH)

    # 创建表
    con.execute(f'''
        CREATE TABLE IF NOT EXISTS {table_name} (
            ts TEXT,
            symbol TEXT,
            open REAL,
            high REAL,
            low REAL,
            close REAL,
            volume REAL,
            PRIMARY KEY (ts, symbol)
        )
    ''')

    # 插入数据
    for _, row in df.iterrows():
        try:
            con.execute(f'''
                INSERT OR REPLACE INTO {table_name} (ts, symbol, open, high, low, close, volume)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (str(row['ts']), symbol, row['open'], row['high'], row['low'], row['close'], row['volume']))
        except Exception as e:
            pass

    con.commit()
    con.close()


def main():
    print('='*70)
    print('DOWNLOAD SMALL TIMEFRAME OHLCV DATA')
    print('='*70)

    ex = create_exchange()

    # 下载最近30天的数据
    end_time = datetime.now()
    start_time = end_time - timedelta(days=30)

    since_ms = int(start_time.timestamp() * 1000)
    until_ms = int(end_time.timestamp() * 1000)

    print(f'\nTime range: {start_time.strftime("%Y-%m-%d")} to {end_time.strftime("%Y-%m-%d")}')

    for symbol_name, symbol in SYMBOLS.items():
        print(f'\n{"="*70}')
        print(f'{symbol_name} ({symbol})')
        print('='*70)

        for tf_name, tf in TIMEFRAMES.items():
            print(f'\n--- {tf_name} ---')

            candles = fetch_candles(ex, symbol, tf, since_ms, until_ms)

            if len(candles) > 0:
                # 转换为DataFrame
                df = pd.DataFrame(candles, columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
                df['ts'] = pd.to_datetime(df['ts'], unit='ms')
                df['symbol'] = symbol_name

                print(f'  Total: {len(df)} candles')
                print(f'  Date range: {df["ts"].min()} to {df["ts"].max()}')

                # 保存
                save_to_db(df, symbol_name, tf_name)
                print(f'  Saved to {DB_PATH}')
            else:
                print(f'  No data')


if __name__ == '__main__':
    main()
