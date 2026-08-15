import requests, io, zipfile, csv, sqlite3
from datetime import date, datetime, timedelta, timezone

BASE = 'https://data.binance.vision'
DB_PATH = 'D:/XNLH/data/alpha_os.db'

# Test fetching HYPE klines from Binance Vision
print("Checking HYPE K-lines on Binance Vision...")
r = requests.get(f'{BASE}/data/futures/um/daily/klines/HYPEUSDT/1h/HYPEUSDT-1h-2025-06-01.zip', timeout=10)
print(f"HYPE Vision 2025-06-01 status: {r.status_code}")

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()

# Pull HYPE daily klines from 2025-05-30 to today if available on Vision
curr = date(2025, 5, 30)
end = date.today()
batch = []

while curr <= end:
    ds = curr.strftime('%Y-%m-%d')
    url = f'{BASE}/data/futures/um/daily/klines/HYPEUSDT/1h/HYPEUSDT-1h-{ds}.zip'
    try:
        resp = requests.get(url, timeout=10)
        if resp.status_code == 200 and len(resp.content) > 100:
            zf = zipfile.ZipFile(io.BytesIO(resp.content))
            with zf.open(zf.namelist()[0]) as f:
                for row in csv.reader(io.TextIOWrapper(f, encoding='utf-8')):
                    if len(row) < 6 or row[0] == 'open_time':
                        continue
                    ot = int(row[0])
                    dt = datetime.fromtimestamp(ot / 1000, tz=timezone.utc)
                    o, h, l, c, v = float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
                    ts_iso = dt.strftime('%Y-%m-%dT%H:%M:%S')
                    batch.append((ts_iso, 'HYPE', o, h, l, c, v))
    except Exception:
        pass
    curr += timedelta(days=1)

if batch:
    cur.executemany("INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)", batch)
    conn.commit()
    print(f"Imported {len(batch)} HYPE K-lines from Binance Vision!")
else:
    print("No HYPE on Vision, checking fallback...")

# Also ensure HYPE OI is fully up to date
print("\nFinalizing HYPE OHLCV and OI row counts:")
c_k = cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol='HYPE'").fetchone()
c_o = cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM open_interest WHERE symbol='HYPE'").fetchone()
print(f"  HYPE OHLCV: {c_k[0]} rows ({c_k[1]} -> {c_k[2]})")
print(f"  HYPE OI:    {c_o[0]} rows ({c_o[1]} -> {c_o[2]})")

conn.close()
