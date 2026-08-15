"""Verify OI data in DB matches Binance Vision download."""
import sqlite3
import requests
import zipfile
import io
import csv
from datetime import datetime

DB_PATH = r"D:\XNLH\data\alpha_os.db"

# Download ETHUSDT metrics for 2025-06-01
url = "https://data.binance.vision/data/futures/um/daily/metrics/ETHUSDT/ETHUSDT-metrics-2025-06-01.zip"
r = requests.get(url, timeout=30)
z = zipfile.ZipFile(io.BytesIO(r.content))
content = z.read(z.namelist()[0]).decode('utf-8')

# Parse and aggregate to hourly
hourly = {}
reader = csv.reader(io.StringIO(content))
next(reader)
for row in reader:
    dt = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
    hour_dt = dt.replace(minute=0, second=0, microsecond=0)
    ts = hour_dt.isoformat()
    oi = float(row[2])
    oi_value = float(row[3])
    hourly[ts] = (oi, oi_value)

# Compare with DB
conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()

print("=== Comparing DB OI vs Binance Vision metrics (ETH 2025-06-01) ===")
print(f"{'ts':<26} {'field':<10} {'DB':>18} {'Vision':>18} {'diff%':>10}")
for ts, (v_oi, v_oiv) in sorted(hourly.items()):
    cur.execute("SELECT oi, oi_value FROM open_interest WHERE ts=? AND symbol='ETH'", (ts,))
    row = cur.fetchone()
    if row:
        for field, db_val, vis_val in [
            ('oi', row[0], v_oi),
            ('oi_value', row[1], v_oiv)
        ]:
            if db_val > 0:
                diff = (db_val - vis_val) / vis_val * 100
            else:
                diff = 0
            if abs(diff) > 0.01:
                print(f"{ts:<26} {field:<10} {db_val:>18.4f} {vis_val:>18.4f} {diff:>9.3f}%")
    else:
        print(f"{ts:<26} NOT IN DB")

# Show first 3 rows side by side
print("\n=== First 3 rows ===")
for ts, (v_oi, v_oiv) in sorted(hourly.items())[:3]:
    cur.execute("SELECT oi, oi_value FROM open_interest WHERE ts=? AND symbol='ETH'", (ts,))
    row = cur.fetchone()
    if row:
        print(f"  {ts}: DB oi={row[0]:,.3f} oiv={row[1]:,.3f} | Vision oi={v_oi:,.3f} oiv={v_oiv:,.3f}")

conn.close()
