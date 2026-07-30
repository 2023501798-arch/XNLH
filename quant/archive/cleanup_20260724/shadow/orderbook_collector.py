"""
盘口数据收集器

每小时记录一次盘口快照:
- 买卖挂单不平衡度
- 最近成交买卖比例
- 资金费率
- 持仓量
- 1h K线 OHLCV

存入 SQLite，积累 3-6 个月后做 Protocol 验证。

用法:
    python shadow/orderbook_collector.py              # 单次采集
    python shadow/orderbook_collector.py --loop       # 每小时循环
    python shadow/orderbook_collector.py --symbols BTC ETH AAVE
"""

import sys
sys.stdout.reconfigure(encoding='utf-8')

import ccxt
import sqlite3
import time
import logging
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path('/opt/xnlh/data/orderbook.db')
LOG_PATH = Path('/opt/xnlh/quant/logs')

DEFAULT_SYMBOLS = [
    'BTC/USDT:USDT',
    'ETH/USDT:USDT',
    'AAVE/USDT:USDT',
    'SOL/USDT:USDT',
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    symbol TEXT NOT NULL,
    -- 价格
    last_price REAL,
    bid REAL,
    ask REAL,
    spread REAL,
    -- 盘口
    bid_wall_20 REAL,
    ask_wall_20 REAL,
    imbalance REAL,
    -- 成交
    buy_vol_50 REAL,
    sell_vol_50 REAL,
    buy_ratio REAL,
    -- 合约
    funding_rate REAL,
    open_interest REAL,
    -- K线 (1h)
    open_1h REAL,
    high_1h REAL,
    low_1h REAL,
    close_1h REAL,
    vol_1h REAL,
    -- 元数据
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_snap_ts ON snapshots(timestamp);
CREATE INDEX IF NOT EXISTS idx_snap_sym ON snapshots(symbol);
CREATE INDEX IF NOT EXISTS idx_snap_sym_ts ON snapshots(symbol, timestamp);
"""

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
)
logger = logging.getLogger('orderbook')


def create_exchange():
    import os
    proxy = os.environ.get('HTTP_PROXY') or os.environ.get('http_proxy')
    config = {'enableRateLimit': True}
    if proxy:
        config['proxies'] = {'http': proxy, 'https': proxy}
    return ccxt.okx(config)


def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.executescript(SCHEMA)
    conn.close()
    logger.info(f'DB: {DB_PATH}')


def collect_snapshot(ex, symbol):
    """采集一个标的的盘口快照"""
    now = datetime.utcnow().isoformat()

    # Ticker
    ticker = ex.fetch_ticker(symbol)
    last = ticker.get('last', 0)
    bid = ticker.get('bid', 0)
    ask = ticker.get('ask', 0)
    spread = ask - bid if bid and ask else 0

    # Order Book (20 档)
    ob = ex.fetch_order_book(symbol, limit=20)
    bid_wall = sum(b[1] for b in ob.get('bids', [])[:20])
    ask_wall = sum(a[1] for a in ob.get('asks', [])[:20])
    imbalance = (bid_wall - ask_wall) / (bid_wall + ask_wall) if (bid_wall + ask_wall) > 0 else 0

    # Recent Trades (50 笔)
    trades = ex.fetch_trades(symbol, limit=50)
    buy_vol = sum(t['amount'] for t in trades if t['side'] == 'buy')
    sell_vol = sum(t['amount'] for t in trades if t['side'] == 'sell')
    buy_ratio = buy_vol / (buy_vol + sell_vol) if (buy_vol + sell_vol) > 0 else 0.5

    # Funding Rate
    funding = 0
    try:
        fr = ex.fetch_funding_rate(symbol)
        funding = fr.get('fundingRate', 0)
    except:
        pass

    # Open Interest
    oi = 0
    try:
        oi_data = ex.fetch_open_interest(symbol)
        oi = oi_data.get('openInterestAmount', 0)
    except:
        pass

    # 1h K线
    ohlcv = ex.fetch_ohlcv(symbol, '1h', limit=1)
    if ohlcv:
        o, h, l, c, v = ohlcv[0][1], ohlcv[0][2], ohlcv[0][3], ohlcv[0][4], ohlcv[0][5]
    else:
        o = h = l = c = v = 0

    return {
        'timestamp': now,
        'symbol': symbol,
        'last_price': last,
        'bid': bid,
        'ask': ask,
        'spread': spread,
        'bid_wall_20': bid_wall,
        'ask_wall_20': ask_wall,
        'imbalance': round(imbalance, 4),
        'buy_vol_50': buy_vol,
        'sell_vol_50': sell_vol,
        'buy_ratio': round(buy_ratio, 4),
        'funding_rate': funding,
        'open_interest': oi,
        'open_1h': o,
        'high_1h': h,
        'low_1h': l,
        'close_1h': c,
        'vol_1h': v,
    }


def save_snapshot(conn, snap):
    """存入数据库"""
    conn.execute(
        """INSERT INTO snapshots
           (timestamp, symbol, last_price, bid, ask, spread,
            bid_wall_20, ask_wall_20, imbalance,
            buy_vol_50, sell_vol_50, buy_ratio,
            funding_rate, open_interest,
            open_1h, high_1h, low_1h, close_1h, vol_1h)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (snap['timestamp'], snap['symbol'], snap['last_price'],
         snap['bid'], snap['ask'], snap['spread'],
         snap['bid_wall_20'], snap['ask_wall_20'], snap['imbalance'],
         snap['buy_vol_50'], snap['sell_vol_50'], snap['buy_ratio'],
         snap['funding_rate'], snap['open_interest'],
         snap['open_1h'], snap['high_1h'], snap['low_1h'], snap['close_1h'], snap['vol_1h']),
    )


def run_once(symbols):
    """单次采集"""
    ex = create_exchange()
    ex.load_markets()
    init_db()
    conn = sqlite3.connect(str(DB_PATH))

    for symbol in symbols:
        try:
            snap = collect_snapshot(ex, symbol)
            save_snapshot(conn, snap)
            logger.info(f'{symbol}: price={snap["last_price"]:.2f} imbalance={snap["imbalance"]:+.3f} buy_ratio={snap["buy_ratio"]:.2f}')
        except Exception as e:
            logger.error(f'{symbol}: {e}')

    conn.commit()
    conn.close()


def run_loop(symbols, interval_seconds=3600):
    """循环采集"""
    logger.info(f'Starting orderbook collector: {symbols}, interval={interval_seconds}s')
    while True:
        try:
            run_once(symbols)
        except Exception as e:
            logger.error(f'Loop error: {e}')

        next_time = datetime.utcnow() + timedelta(seconds=interval_seconds)
        logger.info(f'Next collection: {next_time.strftime("%H:%M")} UTC')
        time.sleep(interval_seconds)


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Orderbook Collector')
    parser.add_argument('--loop', action='store_true', help='Run in loop mode')
    parser.add_argument('--symbols', nargs='+', default=DEFAULT_SYMBOLS, help='Symbols to collect')
    parser.add_argument('--interval', type=int, default=3600, help='Interval in seconds')
    args = parser.parse_args()

    if args.loop:
        run_loop(args.symbols, args.interval)
    else:
        run_once(args.symbols)


if __name__ == '__main__':
    main()
