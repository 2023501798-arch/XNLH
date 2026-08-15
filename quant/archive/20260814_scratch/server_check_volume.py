"""Check what ccxt fetch_ohlcv returns vs raw Binance API — run on server."""
import ccxt
import requests as req
from datetime import datetime, timezone
import sys

print(f"ccxt version: {ccxt.__version__}")

# Same config as live_data.py
config = {'enableRateLimit': True, 'options': {'defaultType': 'future'}}
ex = ccxt.binance(config)

# Fetch BTC OHLCV via ccxt
data = ex.fetch_ohlcv('BTC/USDT:USDT', '1h', limit=3)
print('\n=== ccxt fetch_ohlcv BTC/USDT:USDT ===')
for candle in data:
    ts = datetime.fromtimestamp(candle[0]/1000, tz=timezone.utc)
    print(f'  {ts}  O={candle[1]}  H={candle[2]}  L={candle[3]}  C={candle[4]}  V={candle[5]}')

# Also fetch raw API to see ALL fields
print('\n=== Raw Binance API /fapi/v1/klines ===')
r = req.get('https://fapi.binance.com/fapi/v1/klines?symbol=BTCUSDT&interval=1h&limit=3')
raw = r.json()
for k in raw:
    ts = datetime.fromtimestamp(int(k[0])/1000, tz=timezone.utc)
    print(f'  {ts}')
    print(f'    open={k[1]}  high={k[2]}  low={k[3]}  close={k[4]}')
    print(f'    base_vol (idx5)={k[5]}')
    print(f'    close_time={k[6]}')
    print(f'    quote_vol (idx7)={k[7]}')
    print(f'    trades={k[8]}')
    ratio = float(k[7])/float(k[5]) if float(k[5])>0 else 0
    print(f'    quote/base ratio={ratio:.2f} (should be ~close price)')

# Now check ETH
print('\n=== ETH ===')
data_eth = ex.fetch_ohlcv('ETH/USDT:USDT', '1h', limit=3)
for candle in data_eth:
    ts = datetime.fromtimestamp(candle[0]/1000, tz=timezone.utc)
    print(f'  ccxt: {ts}  C={candle[4]}  V={candle[5]}')

r2 = req.get('https://fapi.binance.com/fapi/v1/klines?symbol=ETHUSDT&interval=1h&limit=3')
for k in r2.json():
    ts = datetime.fromtimestamp(int(k[0])/1000, tz=timezone.utc)
    print(f'  raw:  {ts}  C={k[4]}  base={k[5]}  quote={k[7]}  ratio={float(k[7])/float(k[5]):.2f}')

# Check DB data
print('\n=== DB comparison (last 3 BTC bars) ===')
import sqlite3
conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
cur = conn.cursor()
cur.execute("SELECT ts, close, volume FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts DESC LIMIT 3")
for r in cur.fetchall():
    print(f'  DB: {r[0]}  C={r[1]}  V={r[2]}')
conn.close()
