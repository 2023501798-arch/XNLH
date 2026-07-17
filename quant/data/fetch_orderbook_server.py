"""
Orderbook Collector — Server Version (SQLite)
===============================================
Writes to /opt/xnlh/data/orderbook.db with schema matching IC Scanner.
5-level orderbook + trades + ticker.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import ccxt, sqlite3, time, logging
from datetime import datetime
from pathlib import Path

DB_PATH = '/opt/xnlh/data/orderbook.db'

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger('orderbook')

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    timestamp TEXT NOT NULL,
    symbol TEXT NOT NULL,
    last_price REAL,
    bid REAL,
    ask REAL,
    spread REAL,
    bid_wall_20 REAL,
    ask_wall_20 REAL,
    imbalance REAL,
    buy_vol_50 REAL,
    sell_vol_50 REAL,
    buy_ratio REAL,
    funding_rate REAL,
    open_interest REAL,
    open_1h REAL,
    high_1h REAL,
    low_1h REAL,
    close_1h REAL,
    vol_1h REAL
);
CREATE INDEX IF NOT EXISTS idx_snap_ts ON snapshots(timestamp);
CREATE INDEX IF NOT EXISTS idx_snap_sym ON snapshots(symbol);
CREATE INDEX IF NOT EXISTS idx_snap_sym_ts ON snapshots(symbol, timestamp);
"""


def create_exchange():
    return ccxt.okx({'enableRateLimit': True})


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    conn.close()


def fetch_snapshot(ex, symbol):
    now = datetime.utcnow().isoformat()

    # Order Book (20 levels)
    ob = ex.fetch_order_book(symbol, limit=20)
    bid_wall = sum(b[1] for b in ob.get('bids', [])[:20])
    ask_wall = sum(a[1] for a in ob.get('asks', [])[:20])
    imb = (bid_wall - ask_wall) / (bid_wall + ask_wall) if (bid_wall + ask_wall) > 0 else 0

    bid = ob['bids'][0][0] if ob.get('bids') else 0
    ask = ob['asks'][0][0] if ob.get('asks') else 0
    spread = ask - bid if bid and ask else 0

    # Trades (50 recent)
    trades = ex.fetch_trades(symbol, limit=50)
    buy_vol = sum(t['amount'] for t in trades if t['side'] == 'buy')
    sell_vol = sum(t['amount'] for t in trades if t['side'] == 'sell')
    buy_ratio = buy_vol / (buy_vol + sell_vol) if (buy_vol + sell_vol) > 0 else 0.5

    # Last price
    ticker = ex.fetch_ticker(symbol)
    last = ticker.get('last', 0)

    return (now, symbol, last, bid, ask, spread,
            bid_wall, ask_wall, round(imb, 4),
            buy_vol, sell_vol, round(buy_ratio, 4),
            0, 0,  # FR, OI (skip for speed)
            0, 0, 0, 0, 0)  # 1h OHLCV (skip)


def run_loop(symbols, interval=10):
    ex = create_exchange()
    init_db()
    logger.info(f'Starting collector: {symbols}, interval={interval}s')

    while True:
        conn = sqlite3.connect(DB_PATH)
        for symbol in symbols:
            try:
                snap = fetch_snapshot(ex, symbol)
                conn.execute("""
                    INSERT INTO snapshots
                    (timestamp, symbol, last_price, bid, ask, spread,
                     bid_wall_20, ask_wall_20, imbalance,
                     buy_vol_50, sell_vol_50, buy_ratio,
                     funding_rate, open_interest,
                     open_1h, high_1h, low_1h, close_1h, vol_1h)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, snap)
                logger.info(f'{symbol}: price={snap[2]:.2f} imb={snap[8]:+.3f} spread={snap[5]:.2f}')
            except Exception as e:
                logger.error(f'{symbol}: {e}')
        conn.commit()
        conn.close()
        time.sleep(interval)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--loop', action='store_true')
    parser.add_argument('--symbols', nargs='+', default=[
        'BTC/USDT:USDT', 'ETH/USDT:USDT', 'AAVE/USDT:USDT', 'SOL/USDT:USDT'
    ])
    parser.add_argument('--interval', type=int, default=10)
    args = parser.parse_args()

    if args.loop:
        run_loop(args.symbols, args.interval)
    else:
        ex = create_exchange()
        init_db()
        for symbol in args.symbols:
            snap = fetch_snapshot(ex, symbol)
            conn = sqlite3.connect(DB_PATH)
            conn.execute("""
                INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, snap)
            conn.commit()
            conn.close()
            print(f'{symbol}: {snap[2]:.2f} imb={snap[8]:+.3f}')


if __name__ == '__main__':
    main()
