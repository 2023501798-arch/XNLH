"""
Verify data.binance.vision data row against alpha_os.db
"""
import requests
import io
import zipfile
import csv
import sqlite3

url = "https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1h/BTCUSDT-1h-2024-01-15.zip"
res = requests.get(url, timeout=10)

zf = zipfile.ZipFile(io.BytesIO(res.content))
csv_name = zf.namelist()[0]
with zf.open(csv_name) as f:
    text = io.TextIOWrapper(f)
    reader = csv.reader(text)
    header = next(reader)
    row0 = next(reader)
    print(f"Header: {header}")
    print(f"Data row (2024-01-15 00:00 UTC):")
    print(f"  Open : {row0[1]}")
    print(f"  High : {row0[2]}")
    print(f"  Low  : {row0[3]}")
    print(f"  Close: {row0[4]}")

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
local = conn.execute("SELECT open, high, low, close FROM ohlcv_1h WHERE symbol='BTC' AND ts='2024-01-15T00:00:00'").fetchone()
conn.close()

print(f"\n本地 d:/XNLH/data/alpha_os.db 对应数据:")
print(f"  Open : {local[0]}")
print(f"  High : {local[1]}")
print(f"  Low  : {local[2]}")
print(f"  Close: {local[3]}")

diff = abs(float(row0[4]) - float(local[3]))
print(f"\n官方 Vision 原始文件 vs 本地数据库收盘价差异: {diff:.6f} ({'100% 绝对一致' if diff == 0 else '不一致'})")
