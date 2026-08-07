"""
WebSocket Trades Collector — OKX实时逐笔成交
==============================================
订阅11个币的trades频道，存入SQLite。
用于absorption、distribution等微观结构分析。
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import websocket
import ssl
import json
import sqlite3
import time
import logging
from datetime import datetime
from pathlib import Path

DB_PATH = '/opt/xnlh/data/trades.db'
WS_URL = 'wss://ws.okx.com:8443/ws/v5/public'

SYMBOLS = [
    'BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'SOL-USDT-SWAP',
    'SNDK-USDT-SWAP', 'MU-USDT-SWAP', 'HYPE-USDT-SWAP',
    'SKHYNIX-USDT-SWAP', 'ZEC-USDT-SWAP', 'SPCX-USDT-SWAP',
    'XAU-USDT-SWAP', 'SOXL-USDT-SWAP',
]

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger('ws_trades')

SCHEMA = """
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    symbol TEXT NOT NULL,
    price REAL,
    size REAL,
    side TEXT,
    trade_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_trades_ts ON trades(ts);
CREATE INDEX IF NOT EXISTS idx_trades_sym ON trades(symbol, ts);
"""


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    conn.close()


class TradeCollector:
    def __init__(self, symbols):
        self.symbols = symbols
        self.ws = None
        self.conn = None
        self.buffer = []
        self.flush_interval = 100  # flush every 100 trades
        self.stats = {s: 0 for s in symbols}

    def connect(self):
        self.ws = websocket.create_connection(
            WS_URL,
            sslopt={'cert_reqs': ssl.CERT_NONE},
            timeout=30,
        )
        args = [{'channel': 'trades', 'instId': s} for s in self.symbols]
        self.ws.send(json.dumps({'op': 'subscribe', 'args': args}))
        logger.info(f'Connected, subscribed to {len(self.symbols)} symbols')

    def flush_buffer(self):
        if not self.buffer:
            return
        conn = sqlite3.connect(DB_PATH)
        conn.executemany(
            "INSERT INTO trades (ts, symbol, price, size, side, trade_id) VALUES (?,?,?,?,?,?)",
            self.buffer
        )
        conn.commit()
        conn.close()
        self.buffer = []

    def on_trade(self, trade):
        ts = trade.get('ts', '')
        if ts:
            # Convert ms timestamp to datetime
            ts = datetime.utcfromtimestamp(int(ts) / 1000).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]

        self.buffer.append((
            ts,
            trade.get('instId', ''),
            float(trade.get('px', 0)),
            float(trade.get('sz', 0)),
            trade.get('side', ''),
            trade.get('tradeId', ''),
        ))

        inst = trade.get('instId', '')
        if inst in self.stats:
            self.stats[inst] += 1

        if len(self.buffer) >= self.flush_interval:
            self.flush_buffer()

    def run(self):
        init_db()
        self.connect()

        last_log = time.time()
        while True:
            try:
                resp = self.ws.recv()
                data = json.loads(resp)

                if 'event' in data:
                    if data['event'] == 'error':
                        logger.error(f'WS error: {data}')
                    continue

                if 'data' in data:
                    for trade in data['data']:
                        self.on_trade(trade)

                # Log stats every 60 seconds
                if time.time() - last_log > 60:
                    total = sum(self.stats.values())
                    top3 = sorted(self.stats.items(), key=lambda x: -x[1])[:3]
                    top_str = ', '.join([f'{s.split("-")[0]}:{c}' for s, c in top3])
                    logger.info(f'Total: {total} trades ({top_str})')
                    last_log = time.time()
                    self.flush_buffer()

            except websocket.WebSocketTimeoutException:
                logger.warning('Timeout, reconnecting...')
                try:
                    self.ws.close()
                except:
                    pass
                time.sleep(2)
                self.connect()
            except Exception as e:
                logger.error(f'Error: {e}')
                time.sleep(5)
                try:
                    self.ws.close()
                except:
                    pass
                self.connect()


def main():
    logger.info(f'Starting WebSocket trades collector for {len(SYMBOLS)} symbols')
    collector = TradeCollector(SYMBOLS)
    collector.run()


if __name__ == '__main__':
    main()
