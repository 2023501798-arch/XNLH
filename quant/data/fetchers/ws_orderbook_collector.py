"""
WebSocket Orderbook Collector v5
================================
实时 WebSocket 数据 → 内存维护盘口 → 每4秒截取切片存库

优势:
- 数据延迟 <100ms（vs REST 的 4-5秒）
- 不错过快速变化
- 切片频率跟回测一致（4秒）
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import websocket
import json
import sqlite3
import time
import logging
import threading
from datetime import datetime
from collections import defaultdict

DB_PATH = '/opt/xnlh/data/orderbook.db'
OKX_WS = 'wss://ws.okx.com:8443/ws/v5/public'

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger('ws_orderbook')

SYMBOLS = [
    'BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'SOL-USDT-SWAP',
    'SNDK-USDT-SWAP', 'MU-USDT-SWAP', 'HYPE-USDT-SWAP',
    'SKHYNIX-USDT-SWAP', 'ZEC-USDT-SWAP', 'SPCX-USDT-SWAP',
    'XAU-USDT-SWAP', 'SOXL-USDT-SWAP',
]

# 映射回原始格式
SYMBOL_MAP = {
    'BTC-USDT-SWAP': 'BTC/USDT:USDT',
    'ETH-USDT-SWAP': 'ETH/USDT:USDT',
    'SOL-USDT-SWAP': 'SOL/USDT:USDT',
    'SNDK-USDT-SWAP': 'SNDK/USDT:USDT',
    'MU-USDT-SWAP': 'MU/USDT:USDT',
    'HYPE-USDT-SWAP': 'HYPE/USDT:USDT',
    'SKHYNIX-USDT-SWAP': 'SKHYNIX/USDT:USDT',
    'ZEC-USDT-SWAP': 'ZEC/USDT:USDT',
    'SPCX-USDT-SWAP': 'SPCX/USDT:USDT',
    'XAU-USDT-SWAP': 'XAU/USDT:USDT',
    'SOXL-USDT-SWAP': 'SOXL/USDT:USDT',
}


class OrderbookState:
    """内存中的实时盘口状态。"""

    def __init__(self):
        self.books = {}  # symbol -> {bids: [(price, size)], asks: [...], ts: ...}
        self.last_prices = {}  # symbol -> last_price
        self._lock = threading.Lock()

    def update(self, inst_id: str, bids: list, asks: list):
        """更新某个标的的盘口。"""
        sym = SYMBOL_MAP.get(inst_id, inst_id)
        with self._lock:
            self.books[sym] = {
                'bids': [(float(b[0]), float(b[1])) for b in bids],
                'asks': [(float(a[0]), float(a[1])) for a in asks],
                'ts': datetime.now(),
            }

    def update_price(self, inst_id: str, last_price: float):
        """更新最新价。"""
        sym = SYMBOL_MAP.get(inst_id, inst_id)
        with self._lock:
            self.last_prices[sym] = last_price

    def snapshot(self, symbol: str) -> dict:
        """截取某个标的的盘口切片（跟回测格式一致）。"""
        with self._lock:
            book = self.books.get(symbol)
            if not book or not book['bids'] or not book['asks']:
                return None

            bids = book['bids']
            asks = book['asks']

            bid = bids[0][0]
            ask = asks[0][0]
            spread = ask - bid

            # 20档挂单量
            bid_wall = sum(s for _, s in bids[:20])
            ask_wall = sum(s for _, s in asks[:20])

            # Imbalance
            total = bid_wall + ask_wall
            imbalance = (bid_wall - ask_wall) / total if total > 0 else 0

            # Last price
            last_price = self.last_prices.get(symbol, (bid + ask) / 2)

            return {
                'timestamp': datetime.now().isoformat(),
                'symbol': symbol,
                'last_price': last_price,
                'bid': bid,
                'ask': ask,
                'spread': spread,
                'bid_wall_20': bid_wall,
                'ask_wall_20': ask_wall,
                'imbalance': imbalance,
            }

    def snapshot_all(self) -> list:
        """截取所有标的的切片。"""
        results = []
        for sym in SYMBOL_MAP.values():
            snap = self.snapshot(sym)
            if snap:
                results.append(snap)
        return results


class WebSocketCollector:
    """WebSocket 盘口采集器。"""

    def __init__(self, state: OrderbookState):
        self.state = state
        self.ws = None
        self._running = False

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        # 等数据就绪
        for _ in range(50):
            if self.state.books:
                logger.info(f"WebSocket ready, {len(self.state.books)} symbols")
                return True
            time.sleep(0.1)
        logger.warning("WebSocket no data after 5 seconds")
        return False

    def _run(self):
        while self._running:
            try:
                self.ws = websocket.WebSocketApp(
                    OKX_WS,
                    on_open=self._on_open,
                    on_message=self._on_message,
                    on_error=self._on_error,
                    on_close=self._on_close,
                )
                # 服务器直连，不需要代理
                self.ws.run_forever()
            except Exception as e:
                logger.error(f"WebSocket run error: {e}")
            if self._running:
                logger.info("Reconnecting in 3 seconds...")
                time.sleep(3)

    def _on_open(self, ws):
        logger.info("WebSocket connected")
        # 订阅 books5 + ticker
        args = []
        for sym in SYMBOLS:
            args.append({'channel': 'books5', 'instId': sym})
            args.append({'channel': 'tickers', 'instId': sym})
        ws.send(json.dumps({'op': 'subscribe', 'args': args}))
        logger.info(f"Subscribed to {len(SYMBOLS)} symbols")

    def _on_message(self, ws, msg):
        try:
            data = json.loads(msg)
            if 'data' not in data:
                return

            channel = data.get('arg', {}).get('channel', '')
            inst_id = data.get('arg', {}).get('instId', '')

            if channel == 'books5':
                for book in data['data']:
                    bids = book.get('bids', [])
                    asks = book.get('asks', [])
                    if bids and asks:
                        self.state.update(inst_id, bids, asks)

            elif channel == 'tickers':
                for ticker in data['data']:
                    last = ticker.get('last')
                    if last:
                        self.state.update_price(inst_id, float(last))

        except Exception as e:
            logger.error(f"Message parse error: {e}")

    def _on_error(self, ws, error):
        logger.error(f"WebSocket error: {error}")

    def _on_close(self, ws, close_status_code, close_msg):
        logger.info(f"WebSocket closed")
        self._connected = False

    def stop(self):
        self._running = False
        if self.ws:
            self.ws.close()


class SnapshotSaver:
    """定时截取切片存库。"""

    def __init__(self, state: OrderbookState, db_path: str = DB_PATH, interval: int = 4):
        self.state = state
        self.db_path = db_path
        self.interval = interval
        self._running = False

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        logger.info(f"Snapshot saver started, interval={self.interval}s")

    def _loop(self):
        while self._running:
            try:
                self._save_snapshot()
            except Exception as e:
                logger.error(f"Snapshot save error: {e}")
            time.sleep(self.interval)

    def _save_snapshot(self):
        snapshots = self.state.snapshot_all()
        if not snapshots:
            return

        conn = sqlite3.connect(self.db_path, timeout=10)
        for snap in snapshots:
            conn.execute(
                """INSERT INTO snapshots
                (timestamp, symbol, last_price, bid, ask, spread,
                 bid_wall_20, ask_wall_20, imbalance,
                 buy_vol_50, sell_vol_50, buy_ratio,
                 funding_rate, open_interest)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (snap['timestamp'], snap['symbol'], snap['last_price'],
                 snap['bid'], snap['ask'], snap['spread'],
                 snap['bid_wall_20'], snap['ask_wall_20'], snap['imbalance'],
                 0, 0, 0, 0, 0)
            )
        conn.commit()
        conn.close()
        logger.info(f"Saved {len(snapshots)} snapshots")

    def stop(self):
        self._running = False


def main():
    logger.info("Starting WebSocket Orderbook Collector v5")

    state = OrderbookState()
    ws_collector = WebSocketCollector(state)

    if not ws_collector.start():
        logger.error("Failed to start WebSocket")
        return

    saver = SnapshotSaver(state, interval=4)
    saver.start()

    try:
        while True:
            time.sleep(60)
            # 每分钟打印状态
            for sym in sorted(state.books.keys()):
                snap = state.snapshot(sym)
                if snap:
                    logger.info(f"  {sym}: imb={snap['imbalance']:+.3f} spread={snap['spread']:.4f}")
    except KeyboardInterrupt:
        logger.info("Stopping...")
        ws_collector.stop()
        saver.stop()


if __name__ == '__main__':
    main()
