"""
Binance Real-time Data Collector
=================================
Fetches OI + price data from Binance for the trading system.
Uses ccxt (no API key needed for public data).

Usage:
    python execution/binance_data.py              # Fetch latest data
    python execution/binance_data.py --historical  # Fetch historical backfill
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import ccxt
import sqlite3
import pandas as pd
import time
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = 'D:/XNLH/data/binance_realtime.db'
SYMBOLS = ['BTC/USDT:USDT', 'ETH/USDT:USDT', 'HYPE/USDT:USDT', 'ZEC/USDT:USDT']
SYMBOL_MAP = {
    'BTC/USDT:USDT': 'BTC',
    'ETH/USDT:USDT': 'ETH',
    'HYPE/USDT:USDT': 'HYPE',
    'ZEC/USDT:USDT': 'ZEC',
}


def init_db():
    """Initialize SQLite database."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute('''
        CREATE TABLE IF NOT EXISTS ohlcv_1h (
            ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL,
            PRIMARY KEY (ts, symbol)
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS open_interest (
            ts TEXT, symbol TEXT, oi REAL, oi_value REAL,
            PRIMARY KEY (ts, symbol)
        )
    ''')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_ohlcv_ts ON ohlcv_1h(ts)')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_oi_ts ON open_interest(ts)')
    conn.commit()
    return conn


def create_exchange():
    """Create Binance futures exchange instance."""
    exchange = ccxt.binance({
        'enableRateLimit': True,
        'proxies': {
            'http': 'http://127.0.0.1:10808',
            'https': 'http://127.0.0.1:10808',
        },
        'options': {
            'defaultType': 'future',
        },
    })
    return exchange


def fetch_ohlcv(exchange, symbol, timeframe='1h', since=None, limit=1000):
    """Fetch OHLCV data from Binance."""
    try:
        ohlcv = exchange.fetch_ohlcv(symbol, timeframe, since=since, limit=limit)
        return ohlcv
    except Exception as e:
        print(f'  Error fetching OHLCV for {symbol}: {e}')
        return []


def fetch_oi(exchange, symbol, timeframe='1h', limit=500):
    """Fetch open interest history from Binance."""
    try:
        # Binance futures OI history
        oi_data = exchange.fetch_open_interest_history(symbol, timeframe=timeframe, limit=limit)
        return oi_data
    except Exception as e:
        print(f'  Error fetching OI for {symbol}: {e}')
        return []


def save_ohlcv(conn, data, symbol_name):
    """Save OHLCV data to database."""
    if not data:
        return 0
    records = []
    for candle in data:
        ts = pd.to_datetime(candle[0], unit='ms').isoformat()
        records.append((ts, symbol_name, candle[1], candle[2], candle[3], candle[4], candle[5]))
    conn.executemany('INSERT OR IGNORE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', records)
    conn.commit()
    return len(records)


def save_oi(conn, data, symbol_name):
    """Save OI data to database."""
    if not data:
        return 0
    records = []
    for item in data:
        ts = pd.to_datetime(item['timestamp'], unit='ms').isoformat()
        oi = item.get('openInterest', 0)
        oi_value = item.get('openInterestAmount', 0)
        records.append((ts, symbol_name, float(oi), float(oi_value)))
    conn.executemany('INSERT OR IGNORE INTO open_interest VALUES (?,?,?,?)', records)
    conn.commit()
    return len(records)


def fetch_latest(conn, exchange):
    """Fetch latest data for all symbols."""
    print(f'\n[{datetime.now().strftime("%H:%M:%S")}] Fetching latest data...')

    for symbol in SYMBOLS:
        name = SYMBOL_MAP[symbol]

        # OHLCV (last 100 hours)
        ohlcv = fetch_ohlcv(exchange, symbol, '1h', limit=100)
        n = save_ohlcv(conn, ohlcv, name)
        print(f'  {name} OHLCV: {n} rows')

        # OI (last 100 hours)
        oi = fetch_oi(exchange, symbol, '1h', limit=100)
        n = save_oi(conn, oi, name)
        print(f'  {name} OI: {n} rows')

        time.sleep(0.5)


def fetch_historical(conn, exchange, days=30):
    """Fetch historical data backfill."""
    print(f'\n[{datetime.now().strftime("%H:%M:%S")}] Fetching {days} days historical data...')

    since = int((datetime.now() - timedelta(days=days)).timestamp() * 1000)

    for symbol in SYMBOLS:
        name = SYMBOL_MAP[symbol]
        print(f'\n  {name}:')

        # OHLCV backfill
        all_ohlcv = []
        current_since = since
        while True:
            data = fetch_ohlcv(exchange, symbol, '1h', since=current_since, limit=1000)
            if not data:
                break
            all_ohlcv.extend(data)
            current_since = data[-1][0] + 1
            if len(data) < 1000:
                break
            time.sleep(0.2)

        n = save_ohlcv(conn, all_ohlcv, name)
        print(f'    OHLCV: {n} rows')

        # OI backfill
        all_oi = []
        try:
            oi = fetch_oi(exchange, symbol, '1h', limit=500)
            n = save_oi(conn, oi, name)
            print(f'    OI: {n} rows')
        except:
            print(f'    OI: not available')

        time.sleep(0.5)


def get_latest_data(conn, symbol_name, hours=200):
    """Get latest data for signal generation."""
    oi = pd.read_sql(f'''
        SELECT ts, oi_value FROM open_interest
        WHERE symbol="{symbol_name}" ORDER BY ts DESC LIMIT {hours}
    ''', conn)
    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts').sort_index()

    price = pd.read_sql(f'''
        SELECT ts, open, high, low, close FROM ohlc_1h
        WHERE symbol="{symbol_name}" ORDER BY ts DESC LIMIT {hours}
    ''', conn)
    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts').sort_index()

    return oi.join(price, how='inner')


# ============================================================
#  CLI
# ============================================================

if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Binance Data Collector')
    parser.add_argument('--historical', action='store_true', help='Fetch historical backfill')
    parser.add_argument('--days', type=int, default=30, help='Days to backfill')
    args = parser.parse_args()

    conn = init_db()
    exchange = create_exchange()

    if args.historical:
        fetch_historical(conn, exchange, args.days)
    else:
        fetch_latest(conn, exchange)

    # Show status
    print('\nDatabase status:')
    for table in ['ohlcv_1h', 'open_interest']:
        cur = conn.execute(f'SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM {table} GROUP BY symbol')
        for r in cur.fetchall():
            print(f'  {table}/{r[0]}: {r[1]} rows, {r[2][:10]} to {r[3][:10]}')

    conn.close()
    print('\nDone.')
