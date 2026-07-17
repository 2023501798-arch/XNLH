"""
盘口快照采集器

每 5 分钟拉取 BTC 盘口快照，存入 DuckDB。
用于研究: 盘口变化 → 价格行为

数据结构:
  - 时间戳
  - 买一~买五 价格/数量
  - 卖一~卖五 价格/数量
  - 买盘总量 / 卖盘总量
  - 不平衡度
  - 最近成交买卖比例

用法:
    python data/fetch_orderbook.py              # 单次采集
    python data/fetch_orderbook.py --loop       # 每 5 分钟循环
    python data/fetch_orderbook.py --symbol ETH # 指定标的
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import ccxt
import duckdb
import pandas as pd
import numpy as np
import time
import logging
from datetime import datetime
from pathlib import Path

LOG_DIR = Path('D:/XNLH/quant/logs')
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / 'orderbook.log'),
        logging.StreamHandler(),
    ]
)
logger = logging.getLogger('orderbook')

DB_PATH = 'D:/XNLH/data/market_data.duckdb'
PROXY = 'http://127.0.0.1:7892'

# 建表 SQL
CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS orderbook_snapshots (
    timestamp TIMESTAMP,
    symbol VARCHAR,
    bid1_price DOUBLE, bid1_vol DOUBLE,
    bid2_price DOUBLE, bid2_vol DOUBLE,
    bid3_price DOUBLE, bid3_vol DOUBLE,
    bid4_price DOUBLE, bid4_vol DOUBLE,
    bid5_price DOUBLE, bid5_vol DOUBLE,
    ask1_price DOUBLE, ask1_vol DOUBLE,
    ask2_price DOUBLE, ask2_vol DOUBLE,
    ask3_price DOUBLE, ask3_vol DOUBLE,
    ask4_price DOUBLE, ask4_vol DOUBLE,
    ask5_price DOUBLE, ask5_vol DOUBLE,
    bid_total DOUBLE,
    ask_total DOUBLE,
    imbalance DOUBLE,
    spread DOUBLE,
    mid_price DOUBLE,
    last_price DOUBLE,
    buy_vol_1m DOUBLE,
    sell_vol_1m DOUBLE,
    buy_ratio DOUBLE
)
"""

CREATE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_ob_timestamp ON orderbook_snapshots(timestamp);
CREATE INDEX IF NOT EXISTS idx_ob_symbol ON orderbook_snapshots(symbol);
"""


def create_exchange():
    return ccxt.okx({
        'enableRateLimit': True,
        'proxies': {'http': PROXY, 'https': PROXY},
    })


def fetch_snapshot(ex, symbol='BTC/USDT:USDT'):
    """拉取一次盘口快照"""
    # Order Book
    ob = ex.fetch_order_book(symbol, limit=10)

    bids = ob['bids'][:5]
    asks = ob['asks'][:5]

    # 补齐到 5 档
    while len(bids) < 5:
        bids.append([0, 0])
    while len(asks) < 5:
        asks.append([0, 0])

    bid_total = sum(b[1] for b in bids)
    ask_total = sum(a[1] for a in asks)
    imbalance = (bid_total - ask_total) / (bid_total + ask_total) if (bid_total + ask_total) > 0 else 0
    spread = asks[0][0] - bids[0][0] if asks[0][0] > 0 and bids[0][0] > 0 else 0
    mid_price = (asks[0][0] + bids[0][0]) / 2 if asks[0][0] > 0 and bids[0][0] > 0 else 0

    # Recent Trades (最近 1 分钟)
    try:
        trades = ex.fetch_trades(symbol, limit=50)
        buy_vol = sum(t['amount'] for t in trades if t['side'] == 'buy')
        sell_vol = sum(t['amount'] for t in trades if t['side'] == 'sell')
        buy_ratio = buy_vol / (buy_vol + sell_vol) if (buy_vol + sell_vol) > 0 else 0.5
    except:
        buy_vol = 0
        sell_vol = 0
        buy_ratio = 0.5

    # Last price
    try:
        ticker = ex.fetch_ticker(symbol)
        last_price = ticker['last']
    except:
        last_price = mid_price

    return {
        'timestamp': datetime.now(),
        'symbol': symbol,
        'bid1_price': bids[0][0], 'bid1_vol': bids[0][1],
        'bid2_price': bids[1][0], 'bid2_vol': bids[1][1],
        'bid3_price': bids[2][0], 'bid3_vol': bids[2][1],
        'bid4_price': bids[3][0], 'bid4_vol': bids[3][1],
        'bid5_price': bids[4][0], 'bid5_vol': bids[4][1],
        'ask1_price': asks[0][0], 'ask1_vol': asks[0][1],
        'ask2_price': asks[1][0], 'ask2_vol': asks[1][1],
        'ask3_price': asks[2][0], 'ask3_vol': asks[2][1],
        'ask4_price': asks[3][0], 'ask4_vol': asks[3][1],
        'ask5_price': asks[4][0], 'ask5_vol': asks[4][1],
        'bid_total': bid_total,
        'ask_total': ask_total,
        'imbalance': round(imbalance, 6),
        'spread': round(spread, 2),
        'mid_price': round(mid_price, 2),
        'last_price': last_price,
        'buy_vol_1m': round(buy_vol, 4),
        'sell_vol_1m': round(sell_vol, 4),
        'buy_ratio': round(buy_ratio, 4),
    }


def save_snapshot(snapshot):
    """存入 DuckDB"""
    con = duckdb.connect(DB_PATH)
    con.execute(CREATE_TABLE)
    con.execute(CREATE_INDEX)

    cols = list(snapshot.keys())
    placeholders = ', '.join(['?'] * len(cols))
    col_names = ', '.join(cols)
    values = [snapshot[c] for c in cols]

    con.execute(f"INSERT INTO orderbook_snapshots ({col_names}) VALUES ({placeholders})", values)
    con.close()


def run_once(ex, symbol='BTC/USDT:USDT'):
    """采集一次"""
    snapshot = fetch_snapshot(ex, symbol)
    save_snapshot(snapshot)
    logger.info(f"Snapshot saved: imbalance={snapshot['imbalance']:+.3f} "
                f"spread={snapshot['spread']:.2f} "
                f"buy_ratio={snapshot['buy_ratio']:.2f}")
    return snapshot


def run_loop(symbols=None, interval_sec=300):
    """循环采集多个标的"""
    if symbols is None:
        symbols = ['BTC/USDT:USDT']
    ex = create_exchange()
    logger.info(f"Starting orderbook collector: {symbols}, interval={interval_sec}s")

    while True:
        for symbol in symbols:
            try:
                run_once(ex, symbol)
            except Exception as e:
                logger.error(f"Error ({symbol}): {e}")
        time.sleep(interval_sec)


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Order Book Snapshot Collector')
    parser.add_argument('--loop', action='store_true', help='Run in loop mode')
    parser.add_argument('--symbol', type=str, default='BTC,AAVE,SPCX', help='Symbol(s), comma-separated')
    parser.add_argument('--interval', type=int, default=300, help='Interval in seconds')
    args = parser.parse_args()

    symbol_map = {
        'BTC': 'BTC/USDT:USDT',
        'ETH': 'ETH/USDT:USDT',
        'SPCX': 'SPCX/USDT:USDT',
        'AAVE': 'AAVE/USDT:USDT',
    }
    symbols = [symbol_map.get(s.strip().upper(), s.strip()) for s in args.symbol.split(',')]

    if args.loop:
        run_loop(symbols, args.interval)
    else:
        ex = create_exchange()
        for sym in symbols:
            run_once(ex, sym)


if __name__ == '__main__':
    main()
