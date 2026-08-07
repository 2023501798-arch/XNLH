"""
小级别OHLCV数据下载 — 币安 + OKX 分开存储

用法:
    cd D:/XNLH/quant
    python data/fetch_small_tf.py                        # 下载所有
    python data/fetch_small_tf.py --exchange binance     # 只下载币安
    python data/fetch_small_tf.py --exchange okx         # 只下载OKX
    python data/fetch_small_tf.py --timeframe 5m         # 只下载5m
    python data/fetch_small_tf.py --symbol BTC           # 只下载BTC
    python data/fetch_small_tf.py --days 7               # 只下载最近7天
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import argparse
import time
import sqlite3
from datetime import datetime, timedelta
import ccxt
import pandas as pd
from pathlib import Path


# ============================================================
# 配置
# ============================================================

DB_PATH = Path('D:/XNLH/data/ohlcv_small_tf.db')
PROXY = 'http://127.0.0.1:7892'

# 币安配置
BINANCE_SYMBOLS = {
    'BTC': 'BTC/USDT:USDT',
    'ETH': 'ETH/USDT:USDT',
}

# OKX配置
OKX_SYMBOLS = {
    'BTC': 'BTC-USDT-SWAP',
    'ETH': 'ETH-USDT-SWAP',
}

TIMEFRAMES = {
    '1m': 60_000,
    '5m': 300_000,
    '15m': 900_000,
}

BATCH_SIZE = 300
DELAY_SEC = 0.3


# ============================================================
# 交易所创建
# ============================================================

def create_binance():
    """创建币安交易所"""
    return ccxt.binance({
        'enableRateLimit': True,
        'options': {'defaultType': 'future'},
        'proxies': {'http': PROXY, 'https': PROXY},
    })


def create_okx():
    """创建OKX交易所"""
    return ccxt.okx({
        'enableRateLimit': True,
        'proxies': {'http': PROXY, 'https': PROXY},
    })


# ============================================================
# 数据获取
# ============================================================

def fetch_candles(ex, symbol, timeframe, since_ms, until_ms):
    """获取K线数据"""
    all_candles = []
    cursor = since_ms

    while cursor < until_ms:
        try:
            candles = ex.fetch_ohlcv(symbol, timeframe, since=cursor, limit=BATCH_SIZE)
            if not candles:
                break

            # 过滤时间范围
            candles = [c for c in candles if c[0] <= until_ms]
            all_candles.extend(candles)

            if len(candles) == 0:
                break

            cursor = candles[-1][0] + 1
            time.sleep(DELAY_SEC)

            # 进度
            newest = pd.to_datetime(candles[-1][0], unit='ms')
            print(f'\r    {len(all_candles)} candles, newest={newest.strftime("%Y-%m-%d %H:%M")}', end='', flush=True)

        except Exception as e:
            print(f'\n    Error: {e}')
            time.sleep(2)
            continue

    print()
    return all_candles


# ============================================================
# 数据库操作
# ============================================================

def init_db():
    """初始化数据库"""
    con = sqlite3.connect(DB_PATH)

    # 币安表
    con.execute('''
        CREATE TABLE IF NOT EXISTS binance_klines (
            ts TEXT,
            symbol TEXT,
            timeframe TEXT,
            open REAL,
            high REAL,
            low REAL,
            close REAL,
            volume REAL,
            PRIMARY KEY (ts, symbol, timeframe)
        )
    ''')

    # OKX表
    con.execute('''
        CREATE TABLE IF NOT EXISTS okx_klines (
            ts TEXT,
            symbol TEXT,
            timeframe TEXT,
            open REAL,
            high REAL,
            low REAL,
            close REAL,
            volume REAL,
            PRIMARY KEY (ts, symbol, timeframe)
        )
    ''')

    con.execute('CREATE INDEX IF NOT EXISTS idx_binance_tf ON binance_klines(symbol, timeframe, ts)')
    con.execute('CREATE INDEX IF NOT EXISTS idx_okx_tf ON okx_klines(symbol, timeframe, ts)')

    con.commit()
    con.close()


def save_candles(con, exchange, symbol, timeframe, candles):
    """保存K线数据"""
    table = f'{exchange}_klines'

    for c in candles:
        ts = pd.to_datetime(c[0], unit='ms').strftime('%Y-%m-%d %H:%M:%S')
        try:
            con.execute(f'''
                INSERT OR REPLACE INTO {table} (ts, symbol, timeframe, open, high, low, close, volume)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (ts, symbol, timeframe, c[1], c[2], c[3], c[4], c[5]))
        except:
            pass

    con.commit()


def get_latest_ts(con, exchange, symbol, timeframe):
    """获取最新数据时间"""
    table = f'{exchange}_klines'
    try:
        result = con.execute(f'''
            SELECT MAX(ts) FROM {table}
            WHERE symbol=? AND timeframe=?
        ''', (symbol, timeframe)).fetchone()
        return result[0] if result[0] else None
    except:
        return None


# ============================================================
# 主函数
# ============================================================

def main():
    parser = argparse.ArgumentParser(description='下载小级别OHLCV数据')
    parser.add_argument('--exchange', choices=['binance', 'okx', 'all'], default='all')
    parser.add_argument('--timeframe', choices=['1m', '5m', '15m', 'all'], default='all')
    parser.add_argument('--symbol', choices=['BTC', 'ETH', 'all'], default='all')
    parser.add_argument('--days', type=int, default=30, help='下载天数')
    parser.add_argument('--update', action='store_true', help='增量更新')
    args = parser.parse_args()

    print('='*70)
    print('SMALL TIMEFRAME OHLCV DOWNLOAD')
    print(f'Exchange: {args.exchange}, TF: {args.timeframe}, Symbol: {args.symbol}')
    print('='*70)

    # 初始化数据库
    init_db()

    # 时间范围
    end_time = datetime.now()
    start_time = end_time - timedelta(days=args.days)
    until_ms = int(end_time.timestamp() * 1000)

    # 交易所
    exchanges = []
    if args.exchange in ['binance', 'all']:
        exchanges.append(('binance', create_binance(), BINANCE_SYMBOLS))
    if args.exchange in ['okx', 'all']:
        exchanges.append(('okx', create_okx(), OKX_SYMBOLS))

    # 时间框架
    tfs = list(TIMEFRAMES.keys()) if args.timeframe == 'all' else [args.timeframe]

    # 币种
    symbols_list = ['BTC', 'ETH'] if args.symbol == 'all' else [args.symbol]

    con = sqlite3.connect(DB_PATH)

    for exchange_name, ex, symbols in exchanges:
        print(f'\n{"#"*70}')
        print(f'# {exchange_name.upper()}')
        print('#'*70)

        for tf in tfs:
            tf_ms = TIMEFRAMES[tf]
            print(f'\n--- {tf} ---')

            for symbol_name in symbols_list:
                if symbol_name not in symbols:
                    print(f'  {symbol_name}: skipped (not supported)')
                    continue

                symbol = symbols[symbol_name]
                print(f'\n  {symbol_name} ({symbol}):')

                # 增量更新: 从最新数据开始
                if args.update:
                    latest = get_latest_ts(con, exchange_name, symbol_name, tf)
                    if latest:
                        since_time = pd.to_datetime(latest) + timedelta(seconds=1)
                        since_ms = int(since_time.timestamp() * 1000)
                        print(f'    Updating from {latest}')
                    else:
                        since_ms = int(start_time.timestamp() * 1000)
                else:
                    since_ms = int(start_time.timestamp() * 1000)

                # 下载数据
                candles = fetch_candles(ex, symbol, tf, since_ms, until_ms)

                if len(candles) > 0:
                    save_candles(con, exchange_name, symbol_name, tf, candles)
                    print(f'    Saved: {len(candles)} candles')
                else:
                    print(f'    No new data')

    con.close()

    # 统计
    print('\n' + '='*70)
    print('SUMMARY')
    print('='*70)

    con = sqlite3.connect(DB_PATH)
    for table in ['binance_klines', 'okx_klines']:
        try:
            rows = con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
            symbols = [s[0] for s in con.execute(f'SELECT DISTINCT symbol FROM {table}').fetchall()]
            tfs = [t[0] for t in con.execute(f'SELECT DISTINCT timeframe FROM {table}').fetchall()]
            print(f'\n{table}:')
            print(f'  Rows: {rows:,}')
            print(f'  Symbols: {symbols}')
            print(f'  Timeframes: {tfs}')
        except:
            pass

    con.close()
    print(f'\nDatabase: {DB_PATH}')


if __name__ == '__main__':
    main()
