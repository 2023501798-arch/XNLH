"""
SPCX 数据拉取 — OKX 永续合约

从 OKX 拉取 SPCX/USDT:USDT 的多时间框架 K 线数据，存入 DuckDB。
支持分页获取所有历史数据。

用法:
    cd D:/XNLH/quant
    python data/fetch_spcx.py                    # 拉取所有时间框架
    python data/fetch_spcx.py --timeframe 1m     # 只拉 1m
    python data/fetch_spcx.py --update           # 增量更新
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import argparse
import time
from datetime import datetime
import ccxt
import pandas as pd
import duckdb
from pathlib import Path

# 股价拆分日 — 只拉取此日期之后的数据
SPLIT_DATE = datetime(2026, 6, 2)
SPLIT_DATE_MS = int(SPLIT_DATE.timestamp() * 1000)

DB_PATH = Path('D:/XNLH/data/market_data.duckdb')
SYMBOL = 'SPCX/USDT:USDT'
PROXY = 'http://127.0.0.1:7892'

# OKX API: 每次最多 300 根 K 线
BATCH_SIZE = 300
# 请求间隔 (避免限频)
DELAY_SEC = 0.3

TIMEFRAMES = {
    '1m':  60_000,
    '3m':  180_000,
    '5m':  300_000,
    '15m': 900_000,
    '30m': 1_800_000,
    '1h':  3_600_000,
    '4h':  14_400_000,
    '1d':  86_400_000,
}


def create_exchange():
    return ccxt.okx({
        'enableRateLimit': True,
        'proxies': {'http': PROXY, 'https': PROXY},
    })


def fetch_all_candles(ex, symbol, timeframe, since_ms=None):
    """
    分页获取从 since_ms 开始的所有 K 线

    OKX API 每次最多返回 300 根，需要循环请求。
    since_ms: 起始时间戳 (毫秒)
    """
    all_candles = []
    cursor = since_ms
    retries = 0

    while True:
        try:
            candles = ex.fetch_ohlcv(symbol, timeframe, since=cursor, limit=BATCH_SIZE)
            if not candles:
                break

            all_candles.extend(candles)
            cursor = candles[-1][0] + 1  # 下一批从最后一根之后开始
            retries = 0

            # 进度显示
            newest = pd.to_datetime(candles[-1][0], unit='ms')
            print(f'\r  {timeframe}: {len(all_candles)} candles, newest={newest.strftime("%Y-%m-%d %H:%M")}', end='', flush=True)

            time.sleep(DELAY_SEC)

            # 如果返回的数据少于 BATCH_SIZE，说明到头了
            if len(candles) < BATCH_SIZE:
                break

        except Exception as e:
            retries += 1
            if retries > 3:
                print(f'\n  Error after 3 retries: {e}')
                break
            print(f'\n  Retry {retries}: {e}')
            time.sleep(2)

    print(f'\r  {timeframe}: {len(all_candles)} candles total                    ')
    return all_candles


# 股价拆分日 — 丢弃此日期及之前的数据 (拆股发生在 6/2 当天)
SPLIT_DATE = pd.Timestamp('2026-06-03')


def save_to_duckdb(candles, symbol_name, timeframe):
    """存入 DuckDB"""
    if not candles:
        return 0

    df = pd.DataFrame(candles, columns=['timestamp', 'open', 'high', 'low', 'close', 'vol'])
    df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')

    # 丢弃拆股前的数据
    df = df[df['timestamp'] >= SPLIT_DATE]

    # 去重
    df = df.drop_duplicates(subset='timestamp').sort_values('timestamp').reset_index(drop=True)

    # 表名: spcx_1m, spcx_5m, etc.
    table_name = f'spcx_{timeframe}'

    conn = duckdb.connect(str(DB_PATH))
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            timestamp TIMESTAMP,
            open DOUBLE,
            high DOUBLE,
            low DOUBLE,
            close DOUBLE,
            vol DOUBLE
        )
    """)

    # 删除已存在的数据（避免重复）
    existing = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
    if existing > 0:
        # 增量模式：只插入新数据
        conn.execute(f"""
            INSERT INTO {table_name}
            SELECT * FROM df
            WHERE timestamp NOT IN (SELECT timestamp FROM {table_name})
        """)
    else:
        conn.execute(f"INSERT INTO {table_name} SELECT * FROM df")

    total = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
    conn.close()
    return total


def main():
    parser = argparse.ArgumentParser(description='Fetch SPCX data from OKX')
    parser.add_argument('--timeframe', type=str, help='Single timeframe (1m/3m/5m/15m/30m/1h/4h/1d)')
    parser.add_argument('--update', action='store_true', help='Incremental update mode')
    args = parser.parse_args()

    print(f'Symbol: {SYMBOL}')
    print(f'Database: {DB_PATH}')
    print()

    ex = create_exchange()
    ex.load_markets()

    tfs = [args.timeframe] if args.timeframe else list(TIMEFRAMES.keys())

    for tf in tfs:
        if tf not in TIMEFRAMES:
            print(f'Unknown timeframe: {tf}')
            continue

        print(f'Fetching {tf} (since {SPLIT_DATE.strftime("%Y-%m-%d")})...')
        candles = fetch_all_candles(ex, SYMBOL, tf, since_ms=SPLIT_DATE_MS)
        total = save_to_duckdb(candles, 'spcx', tf)
        print(f'  Saved to spcx_{tf}: {total} rows')

    # 验证
    print()
    print('Database tables:')
    conn = duckdb.connect(str(DB_PATH))
    tables = conn.execute("SELECT table_name FROM information_schema.tables WHERE table_name LIKE 'spcx%'").fetchall()
    for t in tables:
        name = t[0]
        count = conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        try:
            oldest = conn.execute(f"SELECT MIN(timestamp) FROM {name}").fetchone()[0]
            newest = conn.execute(f"SELECT MAX(timestamp) FROM {name}").fetchone()[0]
            print(f'  {name}: {count} rows, {oldest} ~ {newest}')
        except:
            print(f'  {name}: {count} rows')
    conn.close()


if __name__ == '__main__':
    main()
