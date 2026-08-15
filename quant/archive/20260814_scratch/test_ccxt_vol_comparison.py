"""
Check what CCXT fetch_ohlcv returns for volume and close on BTC/USDT:USDT vs Binance Vision
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import sqlite3
import pandas as pd
import requests, io, zipfile, csv
from datetime import datetime, timezone

# Download Binance Vision 2025-06-15 Futures 1H Klines
url = "https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1h/BTCUSDT-1h-2025-06-15.zip"
r = requests.get(url, timeout=10)
zf = zipfile.ZipFile(io.BytesIO(r.content))
with zf.open(zf.namelist()[0]) as f:
    df_vision = pd.read_csv(f)

# If first row contains 'open_time', header is present
if 'open_time' not in df_vision.columns:
    df_vision.columns = ['open_time', 'open', 'high', 'low', 'close', 'volume', 'close_time', 'quote_volume', 'count', 'taker_buy_vol', 'taker_buy_quote_vol', 'ignore']

print("Binance Vision Futures 2025-06-15 (First 5 rows):")
for idx, row in df_vision.head(5).iterrows():
    ot_ms = int(row['open_time'])
    dt = datetime.fromtimestamp(ot_ms/1000, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
    print(f"  ts={dt}: Open={row['open']}, Close={row['close']}, Volume(BTC)={float(row['volume']):,.1f}, QuoteVol(USDT)={float(row['quote_volume']):,.1f}, Trades={row['count']}")

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
df_local = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='BTC' AND ts LIKE '2025-06-15%' ORDER BY ts LIMIT 5", conn)
conn.close()

print("\nLocal DB (alpha_os.db) 2025-06-15 (First 5 rows):")
for idx, row in df_local.iterrows():
    print(f"  ts={row['ts']}: Open={row['open']}, Close={row['close']}, Volume={row['volume']:,.1f}")

print("\nVolume & Close Comparison:")
for idx, v_row in df_vision.head(8).iterrows():
    v_ts = datetime.fromtimestamp(int(v_row['open_time'])/1000, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
    l_row = df_local[df_local['ts'] == v_ts]
    if not l_row.empty:
        v_vol = float(v_row['volume'])
        l_vol = float(l_row.iloc[0]['volume'])
        v_close = float(v_row['close'])
        l_close = float(l_row.iloc[0]['close'])
        trades_count = float(v_row['count'])
        print(f"  ts={v_ts}: Local Close={l_close:.2f} vs Vision Close={v_close:.2f} (Diff={l_close-v_close:+.2f}) | Local Vol={l_vol:,.1f} vs Vision Vol={v_vol:,.1f} (Ratio={l_vol/v_vol:.2f}x) | Vision Trades Count={trades_count:,.0f}")
