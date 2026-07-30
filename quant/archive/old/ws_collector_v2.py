"""
WebSocket Collector v2 — 全频道实时数据
=========================================
trades + tickers + open-interest + funding-rate + liquidation-orders
11个币，全部频道。
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import websocket
import ssl
import json
import sqlite3
import time
import logging
from datetime import datetime

DB_PATH = '/opt/xnlh/data/ws_realtime.db'
WS_URL = 'wss://ws.okx.com:8443/ws/v5/public'

SYMBOLS = [
    'BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'SOL-USDT-SWAP',
    'SNDK-USDT-SWAP', 'MU-USDT-SWAP', 'HYPE-USDT-SWAP',
    'SKHYNIX-USDT-SWAP', 'ZEC-USDT-SWAP', 'SPCX-USDT-SWAP',
    'XAU-USDT-SWAP', 'SOXL-USDT-SWAP',
]

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger('ws')

SCHEMA = """
CREATE TABLE IF NOT EXISTS trades (
    ts TEXT, symbol TEXT, price REAL, size REAL, side TEXT, trade_id TEXT
);
CREATE TABLE IF NOT EXISTS tickers (
    ts TEXT, symbol TEXT, last REAL, bid REAL, ask REAL,
    vol24h REAL, high24h REAL, low24h REAL, change24h REAL
);
CREATE TABLE IF NOT EXISTS open_interest (
    ts TEXT, symbol TEXT, oi REAL, oi_ccy REAL
);
CREATE TABLE IF NOT EXISTS funding_rate (
    ts TEXT, symbol TEXT, rate REAL, next_rate REAL
);
CREATE TABLE IF NOT EXISTS liquidations (
    ts TEXT, symbol TEXT, side TEXT, sz REAL, px REAL
);
CREATE INDEX IF NOT EXISTS idx_trades_ts ON trades(ts, symbol);
CREATE INDEX IF NOT EXISTS idx_tickers_ts ON tickers(ts, symbol);
CREATE INDEX IF NOT EXISTS idx_oi_ts ON open_interest(ts, symbol);
CREATE INDEX IF NOT EXISTS idx_liq_ts ON liquidations(ts, symbol);
"""


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    conn.close()


class WSCollector:
    def __init__(self, symbols):
        self.symbols = symbols
        self.ws = None
        self.buffer = {'trades': [], 'tickers': [], 'oi': [], 'fr': [], 'liq': []}
        self.flush_count = 0
        self.stats = {'trades': 0, 'tickers': 0, 'oi': 0, 'fr': 0, 'liq': 0}

    def connect(self):
        self.ws = websocket.create_connection(
            WS_URL, sslopt={'cert_reqs': ssl.CERT_NONE}, timeout=30
        )
        args = []
        for s in self.symbols:
            args.append({'channel': 'trades', 'instId': s})
            args.append({'channel': 'tickers', 'instId': s})
            args.append({'channel': 'open-interest', 'instId': s})
            args.append({'channel': 'funding-rate', 'instId': s})
        # Liquidation is instType-based, not instId
        args.append({'channel': 'liquidation-orders', 'instType': 'SWAP'})
        self.ws.send(json.dumps({'op': 'subscribe', 'args': args}))
        logger.info(f'Connected: {len(self.symbols)} symbols, {len(args)} channels')

    def flush(self):
        conn = sqlite3.connect(DB_PATH)
        if self.buffer['trades']:
            conn.executemany("INSERT INTO trades VALUES (?,?,?,?,?,?)", self.buffer['trades'])
            self.buffer['trades'] = []
        if self.buffer['tickers']:
            conn.executemany("INSERT INTO tickers VALUES (?,?,?,?,?,?,?,?,?)", self.buffer['tickers'])
            self.buffer['tickers'] = []
        if self.buffer['oi']:
            conn.executemany("INSERT INTO open_interest VALUES (?,?,?,?)", self.buffer['oi'])
            self.buffer['oi'] = []
        if self.buffer['fr']:
            conn.executemany("INSERT INTO funding_rate VALUES (?,?,?,?)", self.buffer['fr'])
            self.buffer['fr'] = []
        if self.buffer['liq']:
            conn.executemany("INSERT INTO liquidations VALUES (?,?,?,?,?)", self.buffer['liq'])
            self.buffer['liq'] = []
        conn.commit()
        conn.close()
        self.flush_count = 0

    def on_message(self, data):
        if 'event' in data:
            return
        if 'data' not in data:
            return

        ch = data.get('arg', {}).get('channel', '')
        now = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]

        for item in data['data']:
            self.flush_count += 1

            if ch == 'trades':
                ts = item.get('ts', '')
                if ts:
                    ts = datetime.utcfromtimestamp(int(ts) / 1000).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]
                self.buffer['trades'].append((
                    ts, item.get('instId', ''), float(item.get('px', 0)),
                    float(item.get('sz', 0)), item.get('side', ''), item.get('tradeId', '')
                ))
                self.stats['trades'] += 1

            elif ch == 'tickers':
                self.buffer['tickers'].append((
                    now, item.get('instId', ''), float(item.get('last', 0)),
                    float(item.get('bidPx', 0)), float(item.get('askPx', 0)),
                    float(item.get('vol24h', 0)), float(item.get('high24h', 0)),
                    float(item.get('low24h', 0)), float(item.get('sodUtc8', 0))
                ))
                self.stats['tickers'] += 1

            elif ch == 'open-interest':
                self.buffer['oi'].append((
                    now, item.get('instId', ''),
                    float(item.get('oi', 0)), float(item.get('oiCcy', 0))
                ))
                self.stats['oi'] += 1

            elif ch == 'funding-rate':
                self.buffer['fr'].append((
                    now, item.get('instId', ''),
                    float(item.get('fundingRate', 0)), float(item.get('nextFundingRate', 0))
                ))
                self.stats['fr'] += 1

            elif ch == 'liquidation-orders':
                ts = item.get('ts', '')
                if ts:
                    ts = datetime.utcfromtimestamp(int(ts) / 1000).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]
                self.buffer['liq'].append((
                    ts, item.get('instId', ''), item.get('side', ''),
                    float(item.get('sz', 0)), float(item.get('px', 0))
                ))
                self.stats['liq'] += 1

        if self.flush_count >= 500:
            self.flush()

    def run(self):
        init_db()
        self.connect()
        last_log = time.time()

        while True:
            try:
                resp = self.ws.recv()
                data = json.loads(resp)
                self.on_message(data)

                if time.time() - last_log > 60:
                    self.flush()
                    total = sum(self.stats.values())
                    parts = [f'{k}:{v}' for k, v in sorted(self.stats.items(), key=lambda x: -x[1]) if v > 0]
                    logger.info(f'Total: {total} ({", ".join(parts)})')
                    last_log = time.time()

            except websocket.WebSocketTimeoutException:
                logger.warning('Timeout, reconnecting...')
                self.flush()
                try:
                    self.ws.close()
                except:
                    pass
                time.sleep(2)
                self.connect()
            except Exception as e:
                logger.error(f'Error: {e}')
                self.flush()
                time.sleep(5)
                try:
                    self.ws.close()
                except:
                    pass
                self.connect()


def main():
    logger.info(f'Starting WebSocket collector: {len(SYMBOLS)} symbols, 5 channels')
    collector = WSCollector(SYMBOLS)
    collector.run()


if __name__ == '__main__':
    main()
