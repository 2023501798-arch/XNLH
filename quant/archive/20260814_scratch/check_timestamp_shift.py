"""
Check Timestamp Shift between Binance Vision and Local DB
"""
import requests
import io
import zipfile
import csv
import sqlite3
import pandas as pd

# Download BTC 2022-06-18 Vision file
url = "https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1h/BTCUSDT-1h-2022-06-18.zip"
r = requests.get(url, timeout=10)
zf = zipfile.ZipFile(io.BytesIO(r.content))
df_vision = pd.read_csv(zf.open(zf.namelist()[0]))

print("Binance Vision 2022-06-18 K-lines (first 5 rows):")
for idx, row in df_vision.head(5).iterrows():
    ot = int(row.iloc[0])
    ct = int(row.iloc[6])
    from datetime import datetime, timezone
    ot_dt = datetime.fromtimestamp(ot/1000, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
    ct_dt = datetime.fromtimestamp(ct/1000, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
    print(f"  Row {idx}: open_time={ot_dt} (Open={row.iloc[1]}, Close={row.iloc[4]}), close_time={ct_dt}")

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
df_local = pd.read_sql("SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='BTC' AND ts LIKE '2022-06-18%' ORDER BY ts LIMIT 5", conn)
conn.close()

print("\nLocal DB 2022-06-18 K-lines (first 5 rows):")
print(df_local)
