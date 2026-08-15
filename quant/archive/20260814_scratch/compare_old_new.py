"""Compare existing DB data vs newly downloaded Futures data for the same timestamps."""
import sqlite3
import requests
import zipfile
import io
import csv
from datetime import datetime

DB_PATH = r"D:\XNLH\data\alpha_os.db"

# Download a known day of ETH futures klines
url = "https://data.binance.vision/data/futures/um/daily/klines/ETHUSDT/1h/ETHUSDT-1h-2025-06-01.zip"
r = requests.get(url, timeout=30)
z = zipfile.ZipFile(io.BytesIO(r.content))
content = z.read(z.namelist()[0]).decode('utf-8')

# Parse futures data
futures_data = {}
reader = csv.reader(io.StringIO(content))
header = next(reader)
for row in reader:
    ts = datetime.utcfromtimestamp(int(row[0]) / 1000).isoformat()
    futures_data[ts] = {
        'open': float(row[1]),
        'high': float(row[2]),
        'low': float(row[3]),
        'close': float(row[4]),
        'volume': float(row[5]),
        'quote_volume': float(row[7]),
    }

# Compare with DB
conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()

print("=== Comparing DB vs Futures download (ETH 2025-06-01) ===")
print(f"{'ts':<26} {'field':<8} {'DB':>14} {'Futures':>14} {'diff%':>10}")
for ts, fdata in sorted(futures_data.items()):
    cur.execute("SELECT open, high, low, close, volume FROM ohlcv_1h WHERE ts=? AND symbol='ETH'", (ts,))
    row = cur.fetchone()
    if row:
        for i, field in enumerate(['open', 'high', 'low', 'close', 'volume']):
            db_val = row[i]
            fut_val = fdata[field]
            if db_val > 0:
                diff_pct = (db_val - fut_val) / fut_val * 100
            else:
                diff_pct = 0
            if abs(diff_pct) > 0.01 or field == 'volume':
                print(f"{ts:<26} {field:<8} {db_val:>14.4f} {fut_val:>14.4f} {diff_pct:>9.3f}%")
    else:
        print(f"{ts:<26} NOT IN DB")

# Also compare volume ratio
print("\n=== Volume comparison (first 5 rows) ===")
for ts, fdata in sorted(futures_data.items())[:5]:
    cur.execute("SELECT volume FROM ohlcv_1h WHERE ts=? AND symbol='ETH'", (ts,))
    row = cur.fetchone()
    if row:
        ratio = row[0] / fdata['volume'] if fdata['volume'] > 0 else 0
        print(f"  {ts}: DB vol={row[0]:,.2f} | Fut vol={fdata['volume']:,.2f} | ratio={ratio:.3f}")

conn.close()
