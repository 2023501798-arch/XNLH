"""Fill 2026-07-31 data."""
import requests
import zipfile
import io
import csv
import sqlite3
from datetime import datetime

DB_PATH = r"D:\XNLH\data\alpha_os.db"
SYMBOLS = {"ETHUSDT": "ETH", "ZECUSDT": "ZEC", "HYPEUSDT": "HYPE"}
BASE = "https://data.binance.vision/data/futures/um"

def download_and_insert(url, symbol_db, table, conn):
    r = requests.get(url, timeout=30)
    if r.status_code != 200:
        print(f"  {symbol_db}: NOT FOUND (HTTP {r.status_code})")
        return 0
    z = zipfile.ZipFile(io.BytesIO(r.content))
    content = z.read(z.namelist()[0]).decode('utf-8')
    
    rows_added = 0
    reader = csv.reader(io.StringIO(content))
    header = next(reader)
    cur = conn.cursor()
    for row in reader:
        try:
            if table == "ohlcv_1h":
                ts = datetime.utcfromtimestamp(int(row[0]) / 1000).isoformat()
                cur.execute(
                    "INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (ts, symbol_db, float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5]))
                )
            elif table == "open_interest":
                dt = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
                hour_dt = dt.replace(minute=0, second=0, microsecond=0)
                ts = hour_dt.isoformat()
                cur.execute(
                    "INSERT OR REPLACE INTO open_interest (ts, symbol, oi, oi_value) VALUES (?, ?, ?, ?)",
                    (ts, symbol_db, float(row[2]), float(row[3]))
                )
            rows_added += 1
        except (ValueError, IndexError):
            continue
    conn.commit()
    return rows_added

conn = sqlite3.connect(DB_PATH)

for binance_sym, db_sym in SYMBOLS.items():
    # Klines
    url = f"{BASE}/daily/klines/{binance_sym}/1h/{binance_sym}-1h-2026-07-31.zip"
    n = download_and_insert(url, db_sym, "ohlcv_1h", conn)
    print(f"{db_sym} OHLCV 07-31: {n} rows")
    
    # OI metrics
    url_oi = f"{BASE}/daily/metrics/{binance_sym}/{binance_sym}-metrics-2026-07-31.zip"
    n_oi = download_and_insert(url_oi, db_sym, "open_interest", conn)
    print(f"{db_sym} OI 07-31: {n_oi} rows (5-min snapshots)")

conn.close()
print("Done!")
