"""
WebSocket 数据源 — 实盘盘口，4秒快照
=====================================
用 websocket-client（同步），代理支持好。
后台线程接收推送 → 更新内存 → 主线程4秒取快照。
"""
import json, time, logging, threading
from datetime import datetime
from typing import Dict, Optional
from dataclasses import dataclass

import websocket

logger = logging.getLogger('ws_datasource')

OKX_WS_PUBLIC = 'wss://ws.okx.com:8443/ws/v5/public'


@dataclass
class OrderbookSnapshot:
    symbol: str
    timestamp: datetime
    last_price: float
    bid: float
    ask: float
    spread: float
    bid_wall_20: float
    ask_wall_20: float
    imbalance: float


class WebSocketDataSource:
    """
    WebSocket 数据源（同步版）。
    后台线程运行 WebSocket，主线程用 get_snapshot() 取快照。
    """

    def __init__(self, symbols: list, proxy: str = None, history_size: int = 500):
        self.symbols = symbols
        self.proxy = proxy
        self.history_size = history_size
        self.orderbooks: Dict[str, dict] = {}
        # 滚动历史缓冲区，用于 Regime 计算
        self.history: Dict[str, list] = {s: [] for s in symbols}
        self._ws = None
        self._running = False
        self._connected = False

    def start(self):
        """启动后台 WebSocket 线程。"""
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

        # 等连接和数据
        for _ in range(50):
            if self.orderbooks:
                logger.info(f"WebSocket ready, {len(self.orderbooks)} symbols")
                return True
            time.sleep(0.1)

        logger.warning("WebSocket no data after 5 seconds")
        return False

    def _run(self):
        """后台线程主循环。"""
        while self._running:
            try:
                # 解析代理
                http_proxy_host = None
                http_proxy_port = None
                if self.proxy:
                    from urllib.parse import urlparse
                    parsed = urlparse(self.proxy)
                    http_proxy_host = parsed.hostname
                    http_proxy_port = parsed.port

                self._ws = websocket.WebSocketApp(
                    OKX_WS_PUBLIC,
                    on_open=self._on_open,
                    on_message=self._on_message,
                    on_error=self._on_error,
                    on_close=self._on_close,
                )

                self._ws.run_forever(
                    http_proxy_host=http_proxy_host,
                    http_proxy_port=http_proxy_port,
                    proxy_type='http',
                )
            except Exception as e:
                logger.error(f"WebSocket run error: {e}")

            if self._running:
                logger.info("Reconnecting in 3 seconds...")
                time.sleep(3)

    def _on_open(self, ws):
        """连接成功，订阅盘口。"""
        logger.info("WebSocket connected")
        self._connected = True

        args = []
        for sym in self.symbols:
            ws_sym = sym.replace('/USDT:USDT', '-USDT-SWAP')
            args.append({'channel': 'books5', 'instId': ws_sym})

        subscribe_msg = json.dumps({'op': 'subscribe', 'args': args})
        ws.send(subscribe_msg)
        logger.info(f"Subscribed to {len(args)} symbols")

    def _on_message(self, ws, msg):
        """接收推送，更新内存。"""
        try:
            data = json.loads(msg)

            if 'data' not in data:
                return

            channel = data.get('arg', {}).get('channel', '')
            if channel != 'books5':
                return

            for book in data['data']:
                inst_id = book.get('instId', '')
                sym = inst_id.replace('-USDT-SWAP', '/USDT:USDT')

                bids = book.get('bids', [])
                asks = book.get('asks', [])

                if not bids or not asks:
                    continue

                bid_price = float(bids[0][0])
                ask_price = float(asks[0][0])

                # 20档挂单量
                bid_wall = sum(float(b[1]) for b in bids[:20])
                ask_wall = sum(float(a[1]) for a in asks[:20])

                # Imbalance
                total = bid_wall + ask_wall
                imbalance = (bid_wall - ask_wall) / total if total > 0 else 0

                snap = {
                    'symbol': sym,
                    'timestamp': datetime.now(),
                    'last_price': (bid_price + ask_price) / 2,
                    'bid': bid_price,
                    'ask': ask_price,
                    'spread': ask_price - bid_price,
                    'bid_wall_20': bid_wall,
                    'ask_wall_20': ask_wall,
                    'imbalance': imbalance,
                    'bids': bids,
                    'asks': asks,
                }
                self.orderbooks[sym] = snap

                # 维护滚动历史（用于 Regime 计算）
                if sym in self.history:
                    self.history[sym].append({
                        'last_price': snap['last_price'],
                        'timestamp': snap['timestamp'],
                    })
                    if len(self.history[sym]) > self.history_size:
                        self.history[sym] = self.history[sym][-self.history_size:]

        except Exception as e:
            logger.error(f"Message parse error: {e}")

    def _on_error(self, ws, error):
        logger.error(f"WebSocket error: {error}")

    def _on_close(self, ws, close_status_code, close_msg):
        logger.info(f"WebSocket closed: {close_status_code} {close_msg}")
        self._connected = False

    def get_snapshot(self, symbol: str) -> Optional[OrderbookSnapshot]:
        """获取某个标的的最新快照。"""
        if symbol not in self.orderbooks:
            return None

        ob = self.orderbooks[symbol]
        return OrderbookSnapshot(
            symbol=ob['symbol'],
            timestamp=ob['timestamp'],
            last_price=ob['last_price'],
            bid=ob['bid'],
            ask=ob['ask'],
            spread=ob['spread'],
            bid_wall_20=ob['bid_wall_20'],
            ask_wall_20=ob['ask_wall_20'],
            imbalance=ob['imbalance'],
        )

    def get_all_snapshots(self) -> Dict[str, OrderbookSnapshot]:
        """获取所有标的的最新快照。"""
        result = {}
        for sym in self.symbols:
            snap = self.get_snapshot(sym)
            if snap:
                result[sym] = snap
        return result

    def get_raw_orderbook(self, symbol: str) -> Optional[dict]:
        return self.orderbooks.get(symbol)

    def get_recent_history(self, symbol: str, n: int = 450) -> list:
        """获取某个标的最近 n 条历史记录（用于 Regime 计算）。"""
        if symbol not in self.history:
            return []
        return self.history[symbol][-n:]

    def stop(self):
        """停止。"""
        self._running = False
        if self._ws:
            self._ws.close()
