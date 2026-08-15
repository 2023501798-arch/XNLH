"""
Live Data Module — Alpha Operating System
==========================================
Real-time data collection from Binance.
Collects: OHLCV, Open Interest, Funding Rate

Usage:
    python alpha_os/live_data.py              # Single fetch
    python alpha_os/live_data.py --live       # Continuous mode
    python alpha_os/live_data.py --backfill   # Historical backfill
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import os
import ccxt
import sqlite3
import pandas as pd
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB_PATH = os.path.join(os.environ.get('XNLH_DATA_DIR', 'D:/XNLH/data'), 'alpha_os.db')
SYMBOLS = {
    'BTC': 'BTC/USDT:USDT',
    'ETH': 'ETH/USDT:USDT',
    'HYPE': 'HYPE/USDT:USDT',
    'ZEC': 'ZEC/USDT:USDT',
}


def init_db():
    """Initialize database with all required tables."""
    conn = sqlite3.connect(DB_PATH)

    conn.execute('''
        CREATE TABLE IF NOT EXISTS ohlcv_1h (
            ts TEXT, symbol TEXT,
            open REAL, high REAL, low REAL, close REAL, volume REAL,
            PRIMARY KEY (ts, symbol)
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS open_interest (
            ts TEXT, symbol TEXT,
            oi REAL, oi_value REAL,
            PRIMARY KEY (ts, symbol)
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS funding_rate (
            ts TEXT, symbol TEXT,
            rate REAL,
            PRIMARY KEY (ts, symbol)
        )
    ''')

    conn.execute('''
        CREATE TABLE IF NOT EXISTS data_log (
            ts TEXT, module TEXT, message TEXT
        )
    ''')

    for t in ['ohlcv_1h', 'open_interest', 'funding_rate']:
        conn.execute(f'CREATE INDEX IF NOT EXISTS idx_{t}_ts ON {t}(ts)')
        conn.execute(f'CREATE INDEX IF NOT EXISTS idx_{t}_sym ON {t}(symbol)')

    conn.commit()
    return conn


def create_exchange():
    """Create Binance futures exchange (with proxy only if run locally)."""
    config = {
        'enableRateLimit': True,
        'options': {'defaultType': 'future'},
    }
    # Only use proxy when running locally on Windows
    if os.name == 'nt':
        config['proxies'] = {
            'http': 'http://127.0.0.1:10808',
            'https': 'http://127.0.0.1:10808',
        }
    return ccxt.binance(config)


def log(conn, message, module='live_data'):
    """Log a message to database and print."""
    ts = datetime.now(timezone.utc).isoformat()
    conn.execute('INSERT INTO data_log VALUES (?,?,?)', (ts, module, message))
    conn.commit()
    print(f'[{datetime.now(timezone.utc).strftime("%H:%M:%S")} UTC] {message}')


# ============================================================
#  Fetch Functions
# ============================================================

def fetch_ohlcv(exchange, symbol, limit=100):
    """Fetch latest OHLCV candles."""
    try:
        data = exchange.fetch_ohlcv(symbol, '1h', limit=limit)
        return data
    except Exception as e:
        return []


def fetch_oi(exchange, symbol, limit=100):
    """Fetch open interest history."""
    try:
        data = exchange.fetch_open_interest_history(symbol, timeframe='1h', limit=limit)
        return data
    except Exception as e:
        return []


def fetch_funding(exchange, symbol, limit=100):
    """Fetch funding rate history."""
    try:
        data = exchange.fetch_funding_rate_history(symbol, limit=limit)
        return data
    except Exception as e:
        return []


# ============================================================
#  Save Functions
# ============================================================

def save_ohlcv(conn, data, symbol_name):
    """Save OHLCV data.

    Uses INSERT OR REPLACE (not IGNORE) because fetch_ohlcv returns the
    latest state of each candle — the currently forming candle is incomplete
    on first fetch and must be updated on subsequent fetches until it closes.
    """
    if not data:
        return 0
    records = []
    for candle in data:
        ts = pd.to_datetime(candle[0], unit='ms', utc=True).strftime('%Y-%m-%dT%H:%M:%S')
        records.append((ts, symbol_name, candle[1], candle[2], candle[3], candle[4], candle[5]))
    conn.executemany('INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', records)
    conn.commit()
    return len(records)


def save_oi(conn, data, symbol_name):
    """Save OI data.

    Field mapping (CCXT >= 4.x):
        openInterestAmount = raw token amount (e.g. 109419 BTC)
        openInterestValue  = USDT value (e.g. $6.87B)

    Legacy field (CCXT < 4.x, pre-2026-07-13):
        openInterest = USDT value (same as openInterestValue)

    We store:
        oi      = raw token amount (openInterestAmount)
        oi_value = USDT value (openInterestValue, with fallback)

    Bug history: before 2026-08-03, code used openInterestAmount for oi_value,
    which stored raw token amount instead of USDT value after CCXT changed
    its field semantics on 2026-07-13. This caused a 99.998% OI drop in the
    database, corrupting factor signals from 2026-07-13 onward.
    """
    if not data:
        return 0
    records = []
    skipped = 0
    for item in data:
        ts = pd.to_datetime(item['timestamp'], unit='ms', utc=True).strftime('%Y-%m-%dT%H:%M:%S')
        # oi = raw token amount (base currency)
        oi = float(item.get('openInterestAmount', item.get('openInterest', 0)))
        # oi_value = USDT value (quote currency) — this is what the factor uses
        oi_val = float(item.get('openInterestValue',
                                item.get('openInterest', oi)))
        # Sanity check: skip records where oi_value is 0 or negative
        # (API glitch or field mapping change would produce garbage)
        if oi_val <= 0:
            skipped += 1
            continue
        records.append((ts, symbol_name, oi, oi_val))
    if records:
        conn.executemany('INSERT OR REPLACE INTO open_interest VALUES (?,?,?,?)', records)
        conn.commit()
    if skipped > 0:
        print(f'  [{symbol_name}] WARNING: Skipped {skipped} OI records with invalid oi_value (<=0)')
    return len(records)


def save_funding(conn, data, symbol_name):
    """Save funding rate data."""
    if not data:
        return 0
    records = []
    for item in data:
        ts = pd.to_datetime(item['timestamp'], unit='ms', utc=True).strftime('%Y-%m-%dT%H:%M:%S')
        rate = float(item.get('fundingRate', 0))
        records.append((ts, symbol_name, rate))
    conn.executemany('INSERT OR IGNORE INTO funding_rate VALUES (?,?,?)', records)
    conn.commit()
    return len(records)


# ============================================================
#  Main Fetch Logic
# ============================================================

def fetch_all(conn, exchange, symbols=None):
    """Fetch all data for all symbols."""
    if symbols is None:
        symbols = SYMBOLS

    total = {'ohlcv': 0, 'oi': 0, 'funding': 0}

    for name, symbol in symbols.items():
        # OHLCV
        data = fetch_ohlcv(exchange, symbol)
        n = save_ohlcv(conn, data, name)
        total['ohlcv'] += n

        # OI
        data = fetch_oi(exchange, symbol)
        n = save_oi(conn, data, name)
        total['oi'] += n

        # Funding
        data = fetch_funding(exchange, symbol)
        n = save_funding(conn, data, name)
        total['funding'] += n

        time.sleep(0.5)

    return total


def backfill(conn, exchange, days=30, symbols=None):
    """Backfill historical data."""
    if symbols is None:
        symbols = SYMBOLS

    since = int((datetime.now() - timedelta(days=days)).timestamp() * 1000)

    for name, symbol in symbols.items():
        log(conn, f'Backfilling {name} ({days} days)...')

        # OHLCV
        all_data = []
        current_since = since
        while True:
            data = fetch_ohlcv(exchange, symbol, limit=1000)
            if not data:
                break
            all_data.extend(data)
            current_since = data[-1][0] + 1
            if len(data) < 1000:
                break
            time.sleep(0.2)
        n = save_ohlcv(conn, all_data, name)
        log(conn, f'  {name} OHLCV: {n} rows')

        # OI
        data = fetch_oi(exchange, symbol, limit=500)
        n = save_oi(conn, data, name)
        log(conn, f'  {name} OI: {n} rows')

        # Funding
        data = fetch_funding(exchange, symbol, limit=500)
        n = save_funding(conn, data, name)
        log(conn, f'  {name} Funding: {n} rows')

        time.sleep(0.5)


# ============================================================
#  Status
# ============================================================

def show_status(conn):
    """Show database status."""
    print('\nDatabase Status:')
    for table in ['ohlcv_1h', 'open_interest', 'funding_rate']:
        cur = conn.execute(f'SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM {table} GROUP BY symbol')
        rows = cur.fetchall()
        if rows:
            print(f'\n  {table}:')
            for r in rows:
                print(f'    {r[0]}: {r[1]} rows, {r[2][:10]} to {r[3][:10]}')


# ============================================================
#  Live Mode
# ============================================================

def live_mode(conn, exchange, interval=300):
    """Run in live mode, fetching data periodically."""
    log(conn, f'Starting live mode (interval={interval}s)')

    while True:
        try:
            total = fetch_all(conn, exchange)
            log(conn, f'Fetched: OHLCV={total["ohlcv"]} OI={total["oi"]} Funding={total["funding"]}')
            time.sleep(interval)
        except KeyboardInterrupt:
            log(conn, 'Stopped by user')
            break
        except Exception as e:
            log(conn, f'Error: {e}')
            time.sleep(60)


# ============================================================
#  CLI
# ============================================================

if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Alpha OS - Live Data')
    parser.add_argument('--live', action='store_true', help='Continuous mode')
    parser.add_argument('--backfill', action='store_true', help='Historical backfill')
    parser.add_argument('--days', type=int, default=30, help='Backfill days')
    parser.add_argument('--interval', type=int, default=300, help='Live interval (seconds)')
    args = parser.parse_args()

    conn = init_db()
    exchange = create_exchange()

    if args.backfill:
        backfill(conn, exchange, args.days)
    elif args.live:
        live_mode(conn, exchange, args.interval)
    else:
        total = fetch_all(conn, exchange)
        print(f'\nFetched: OHLCV={total["ohlcv"]} OI={total["oi"]} Funding={total["funding"]}')

    show_status(conn)
    conn.close()
