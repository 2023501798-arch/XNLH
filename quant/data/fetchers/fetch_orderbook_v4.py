"""
Orderbook Collector v4 — Fixed USDT Depth
==========================================
v3 基础上新增：固定 USDT 深度的 imbalance 计算。

不变: 前20档聚合（原有逻辑）
新增: 累计到固定 USDT 金额后计算 imbalance
  - imb_1000u: 累计 1000 USDT 的 imbalance
  - imb_5000u: 累计 5000 USDT 的 imbalance

这样 BTC 和小币可以在同一个 USDT 尺度下比较。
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
    vol_1h REAL,
    imb_1000u REAL,
    imb_5000u REAL,
    imb_10000u REAL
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

BUCKET_SIZES = {
    'BTC/USDT:USDT': 10.0,
    'ETH/USDT:USDT': 1.0,
    'SOL/USDT:USDT': 0.05,
    'default': 0.01,
}


def create_exchange():
    return ccxt.okx({'enableRateLimit': True})


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    conn.close()


def add_column_if_missing(col, col_type):
    """安全加列，已存在则跳过。"""
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute(f"ALTER TABLE snapshots ADD COLUMN {col} {col_type}")
        conn.commit()
    except sqlite3.OperationalError:
        pass
    conn.close()


def aggregate_orderbook(ob, bucket_size):
    """Aggregate orderbook by price buckets."""
    bid_agg = defaultdict(float)
    for b in ob.get('bids', []):
        bucket = round(b[0] / bucket_size) * bucket_size
        bid_agg[bucket] += b[1]

    ask_agg = defaultdict(float)
    for a in ob.get('asks', []):
        bucket = round(a[0] / bucket_size) * bucket_size
        ask_agg[bucket] += a[1]

    sorted_bids = sorted(bid_agg.items(), key=lambda x: -x[0])[:20]
    sorted_asks = sorted(ask_agg.items(), key=lambda x: x[0])[:20]

    bid_wall = sum(b[1] for b in sorted_bids)
    ask_wall = sum(a[1] for a in sorted_asks)
    imb = (bid_wall - ask_wall) / (bid_wall + ask_wall) if (bid_wall + ask_wall) > 0 else 0

    bid_price = sorted_bids[0][0] if sorted_bids else 0
    ask_price = sorted_asks[0][0] if sorted_asks else 0

    return bid_price, ask_price, bid_wall, ask_wall, imb, sorted_bids, sorted_asks


def fixed_usdt_imbalance(sorted_bids, sorted_asks, usdt_target):
    """计算固定 USDT 深度的 imbalance。

    从最优价开始累加，直到 bid/ask 各累计到 usdt_target USDT，
    然后计算 imbalance。
    """
    bid_usd = 0.0
    bid_levels = 0
    for price, qty in sorted_bids:
        bid_usd += price * qty
        bid_levels += 1
        if bid_usd >= usdt_target:
            break

    ask_usd = 0.0
    ask_levels = 0
    for price, qty in sorted_asks:
        ask_usd += price * qty
        ask_levels += 1
        if ask_usd >= usdt_target:
            break

    total = bid_usd + ask_usd
    if total == 0:
        return 0.0, bid_levels, ask_levels
    imb = (bid_usd - ask_usd) / total
    return round(imb, 4), bid_levels, ask_levels


def fetch_snapshot(ex, symbol):
    now = datetime.utcnow().isoformat()
    bucket_size = BUCKET_SIZES.get(symbol, BUCKET_SIZES['default'])

    ob = ex.fetch_order_book(symbol, limit=20)
    bid_price, ask_price, bid_wall, ask_wall, imb, sorted_bids, sorted_asks = aggregate_orderbook(ob, bucket_size)

    # 固定 USDT imbalance
    imb_1000u, _, _ = fixed_usdt_imbalance(sorted_bids, sorted_asks, 1000)
    imb_5000u, _, _ = fixed_usdt_imbalance(sorted_bids, sorted_asks, 5000)
    imb_10000u, _, _ = fixed_usdt_imbalance(sorted_bids, sorted_asks, 10000)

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
            0, 0, 0, 0, 0, 0, 0,
            imb_1000u, imb_5000u, imb_10000u)


def run_loop(symbols, interval):
    ex = create_exchange()
    init_db()
    # 安全加新列
    add_column_if_missing('imb_1000u', 'REAL')
    add_column_if_missing('imb_5000u', 'REAL')
    add_column_if_missing('imb_10000u', 'REAL')

    logger.info(f'Starting v4: {len(symbols)} symbols, interval={interval}s, fixed USDT imb (1k/5k/10k)')
    while True:
        conn = sqlite3.connect(DB_PATH)
        for symbol in symbols:
            try:
                snap = fetch_snapshot(ex, symbol)
                conn.execute(
                    "INSERT INTO snapshots (timestamp,symbol,last_price,bid,ask,spread,"
                    "bid_wall_20,ask_wall_20,imbalance,buy_vol_50,sell_vol_50,buy_ratio,"
                    "funding_rate,open_interest,open_1h,high_1h,low_1h,close_1h,vol_1h,"
                    "imb_1000u,imb_5000u,imb_10000u) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", snap
                )
                logger.info(f'{symbol}: price={snap[2]:.2f} imb={snap[8]:+.3f} 1k={snap[19]:+.3f} 5k={snap[20]:+.3f} 10k={snap[21]:+.3f}')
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
        add_column_if_missing('imb_1000u', 'REAL')
        add_column_if_missing('imb_5000u', 'REAL')
        add_column_if_missing('imb_10000u', 'REAL')
        for s in args.symbols:
            snap = fetch_snapshot(ex, s)
            conn = sqlite3.connect(DB_PATH)
            conn.execute(
                "INSERT INTO snapshots (timestamp,symbol,last_price,bid,ask,spread,"
                "bid_wall_20,ask_wall_20,imbalance,buy_vol_50,sell_vol_50,buy_ratio,"
                "funding_rate,open_interest,open_1h,high_1h,low_1h,close_1h,vol_1h,"
                "imb_1000u,imb_5000u,imb_10000u) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", snap
            )
            conn.commit(); conn.close()
            print(f'{s}: {snap[2]:.2f} imb={snap[8]:+.3f} 1k={snap[19]:+.3f} 5k={snap[20]:+.3f} 10k={snap[21]:+.3f}')


if __name__ == '__main__':
    main()
