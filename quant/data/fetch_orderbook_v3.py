"""
Orderbook Collector v3 — Price Bucket Aggregation
===================================================
Same as v2, but aggregates orderbook by price buckets to reduce noise.

BTC: $10 buckets (消除0.01级别的噪声单)
ETH: $1 buckets
Others: $0.10 buckets

This gives a cleaner imbalance signal by removing tiny orders.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import ccxt, sqlite3, time, logging
from datetime import datetime
from collections import defaultdict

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

SYMBOLS = [
    'SNDK/USDT:USDT', 'MU/USDT:USDT', 'HYPE/USDT:USDT',
    'SKHYNIX/USDT:USDT', 'ZEC/USDT:USDT', 'SPCX/USDT:USDT',
    'XAU/USDT:USDT', 'SOXL/USDT:USDT', 'SOL/USDT:USDT',
    'BTC/USDT:USDT', 'ETH/USDT:USDT',
]

# Price bucket sizes (to reduce noise)
BUCKET_SIZES = {
    'BTC/USDT:USDT': 10.0,    # $10 buckets
    'ETH/USDT:USDT': 1.0,     # $1 buckets
    'SOL/USDT:USDT': 0.05,    # $0.05 buckets
    'default': 0.01,           # $0.01 for small coins
}


def create_exchange():
    return ccxt.okx({'enableRateLimit': True})


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    conn.close()


def aggregate_orderbook(ob, bucket_size):
    """Aggregate orderbook by price buckets to reduce noise."""
    bid_agg = defaultdict(float)
    for b in ob.get('bids', []):
        bucket = round(b[0] / bucket_size) * bucket_size
        bid_agg[bucket] += b[1]

    ask_agg = defaultdict(float)
    for a in ob.get('asks', []):
        bucket = round(a[0] / bucket_size) * bucket_size
        ask_agg[bucket] += a[1]

    # Sort and take top 20 buckets
    sorted_bids = sorted(bid_agg.items(), key=lambda x: -x[0])[:20]
    sorted_asks = sorted(ask_agg.items(), key=lambda x: x[0])[:20]

    bid_wall = sum(b[1] for b in sorted_bids)
    ask_wall = sum(a[1] for a in sorted_asks)
    imb = (bid_wall - ask_wall) / (bid_wall + ask_wall) if (bid_wall + ask_wall) > 0 else 0

    bid_price = sorted_bids[0][0] if sorted_bids else 0
    ask_price = sorted_asks[0][0] if sorted_asks else 0

    return bid_price, ask_price, bid_wall, ask_wall, imb


def fetch_snapshot(ex, symbol):
    now = datetime.utcnow().isoformat()
    bucket_size = BUCKET_SIZES.get(symbol, BUCKET_SIZES['default'])

    ob = ex.fetch_order_book(symbol, limit=20)
    bid_price, ask_price, bid_wall, ask_wall, imb = aggregate_orderbook(ob, bucket_size)

    spread = ask_price - bid_price if bid_price and ask_price else 0
    trades = ex.fetch_trades(symbol, limit=50)
    buy_vol = sum(t['amount'] for t in trades if t['side'] == 'buy')
    sell_vol = sum(t['amount'] for t in trades if t['side'] == 'sell')
    buy_ratio = buy_vol / (buy_vol + sell_vol) if (buy_vol + sell_vol) > 0 else 0.5
    ticker = ex.fetch_ticker(symbol)
    last = ticker.get('last', 0)

    return (now, symbol, last, bid_price, ask_price, spread,
            bid_wall, ask_wall, round(imb, 4),
            buy_vol, sell_vol, round(buy_ratio, 4),
            0, 0, 0, 0, 0, 0, 0)


def run_loop(symbols, interval=10):
    ex = create_exchange()
    init_db()
    logger.info(f'Starting v3: {len(symbols)} symbols, interval={interval}s, bucket aggregation')
    while True:
        conn = sqlite3.connect(DB_PATH)
        for symbol in symbols:
            try:
                snap = fetch_snapshot(ex, symbol)
                conn.execute(
                    "INSERT INTO snapshots (timestamp,symbol,last_price,bid,ask,spread,"
                    "bid_wall_20,ask_wall_20,imbalance,buy_vol_50,sell_vol_50,buy_ratio,"
                    "funding_rate,open_interest,open_1h,high_1h,low_1h,close_1h,vol_1h) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", snap
                )
                logger.info(f'{symbol}: price={snap[2]:.2f} imb={snap[8]:+.3f}')
            except Exception as e:
                logger.error(f'{symbol}: {e}')
        conn.commit()
        conn.close()
        time.sleep(interval)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--loop', action='store_true')
    parser.add_argument('--symbols', nargs='+', default=SYMBOLS)
    parser.add_argument('--interval', type=int, default=10)
    args = parser.parse_args()
    if args.loop:
        run_loop(args.symbols, args.interval)
    else:
        ex = create_exchange()
        init_db()
        for s in args.symbols:
            snap = fetch_snapshot(ex, s)
            conn = sqlite3.connect(DB_PATH)
            conn.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", snap)
            conn.commit(); conn.close()
            print(f'{s}: {snap[2]:.2f} imb={snap[8]:+.3f}')


if __name__ == '__main__':
    main()
