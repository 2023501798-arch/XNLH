"""
Search what matches Local Close = 104,418.60
"""
import requests, io, zipfile, csv
import pandas as pd

# Download the entire month of 2025-06 for BTC Futures
url = "https://data.binance.vision/data/futures/um/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-2025-06.zip"
r = requests.get(url, timeout=10)
zf = zipfile.ZipFile(io.BytesIO(r.content))
with zf.open(zf.namelist()[0]) as f:
    df_m = pd.read_csv(f)

if 'open_time' not in df_m.columns:
    df_m.columns = ['open_time', 'open', 'high', 'low', 'close', 'volume', 'close_time', 'quote_volume', 'count', 'taker_buy_vol', 'taker_buy_quote_vol', 'ignore']

# Find where close is close to 104,418.60
match = df_m[(df_m['close'] >= 104400) & (df_m['close'] <= 104450)]
print("Matches in 2025-06 Futures:")
from datetime import datetime, timezone
for idx, row in match.iterrows():
    ot_ms = int(row['open_time'])
    dt = datetime.fromtimestamp(ot_ms/1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    print(f"  Futures timestamp: {dt}, Close={row['close']}, Vol={row['volume']}")

# Download Coin-M futures for 2025-06-15
url_cm = "https://data.binance.vision/data/futures/cm/daily/klines/BTCUSD_PERP/1h/BTCUSD_PERP-1h-2025-06-15.zip"
r_cm = requests.get(url_cm, timeout=10)
if r_cm.status_code == 200:
    zf_cm = zipfile.ZipFile(io.BytesIO(r_cm.content))
    with zf_cm.open(zf_cm.namelist()[0]) as f:
        df_cm = pd.read_csv(f)
    print("\nCoin-M BTCUSD_PERP on 2025-06-15 (first 3 rows):")
    for idx, row in df_cm.head(3).iterrows():
        ot_ms = int(row.iloc[0])
        dt = datetime.fromtimestamp(ot_ms/1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
        print(f"  Coin-M ts={dt}, Close={row.iloc[4]}, Vol(contracts)={row.iloc[5]}")

# Download Spot for 2025-06-15
url_spot = "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1h/BTCUSDT-1h-2025-06-15.zip"
r_sp = requests.get(url_spot, timeout=10)
if r_sp.status_code == 200:
    zf_sp = zipfile.ZipFile(io.BytesIO(r_sp.content))
    with zf_sp.open(zf_sp.namelist()[0]) as f:
        df_sp = pd.read_csv(f)
    print("\nSpot BTCUSDT on 2025-06-15 (first 3 rows):")
    for idx, row in df_sp.head(3).iterrows():
        ot_ms = int(row.iloc[0])
        dt = datetime.fromtimestamp(ot_ms/1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
        print(f"  Spot ts={dt}, Close={row.iloc[4]}, Vol={row.iloc[5]}")
