#!/usr/bin/env python3
"""Final fix: ZEC 9h gap (2025-12-31 23:00 → 2026-01-01 08:00)
and verify all data."""
import requests, io, zipfile, csv, sqlite3
from datetime import date, datetime, timezone

BASE = 'https://data.binance.vision'
DB = '/opt/xnlh/data/alpha_os.db'

def fetch_klines(sym, d):
    ds = d.strftime('%Y-%m-%d')
    url = f'{BASE}/data/futures/um/daily/klines/{sym}/1h/{sym}-1h-{ds}.zip'
    try:
        r = requests.get(url, timeout=30)
        if r.status_code != 200 or len(r.content) < 100:
            return None
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        fname = zf.namelist()[0]
        with zf.open(fname) as f:
            text_f = io.TextIOWrapper(f, encoding='utf-8')
            rows = []
            for row in csv.reader(text_f):
                if len(row) < 6 or not row[0].isdigit():
                    continue
                ot = int(row[0])
                dt = datetime.fromtimestamp(ot / 1000, tz=timezone.utc)
                o, h, l, c, v = float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
                ts_iso = dt.strftime('%Y-%m-%dT%H:%M:%S')
                rows.append((ts_iso, o, h, l, c, v))
            return rows if rows else None
    except:
        return None

conn = sqlite3.connect(DB)
cur = conn.cursor()

# ZEC 2026-01-01 data
print("=== ZEC 2026-01-01 ===")
data = fetch_klines('ZECUSDT', date(2026, 1, 1))
if data:
    for ts, o, h, l, c, v in data:
        cur.execute(
            'INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?)',
            (ts, 'ZEC', o, h, l, c, v)
        )
    conn.commit()
    print(f"  Inserted {len(data)} rows")
else:
    print("  No data from Vision (2026-01-01 might not be available yet)")

# Final verification
print(f"\n{'='*70}")
print("  FINAL DATA STATUS")
print(f"{'='*70}")

for sym in ['BTC', 'ETH', 'HYPE', 'ZEC']:
    r = cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchone()
    oi_r = cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM open_interest WHERE symbol=?", (sym,)).fetchone()
    
    # Gap check
    gaps = cur.execute(f"""
        WITH t1 AS (
            SELECT ts, LAG(ts) OVER (ORDER BY ts) as prev_ts
            FROM ohlcv_1h WHERE symbol='{sym}'
        )
        SELECT COUNT(*), MAX((julianday(ts) - julianday(prev_ts)) * 24)
        FROM t1 WHERE prev_ts IS NOT NULL 
          AND (julianday(ts) - julianday(prev_ts)) * 24 > 2
    """).fetchone()
    
    vol0 = cur.execute(f"SELECT COUNT(*) FROM ohlcv_1h WHERE symbol='{sym}' AND volume <= 0").fetchone()[0]
    
    print(f"\n  {sym}:")
    print(f"    OHLCV: {r[0]} rows | {r[1]} → {r[2]}")
    print(f"    OI:    {oi_r[0]} rows | {oi_r[1]} → {oi_r[2]}")
    print(f"    Gaps:  {gaps[0]} (max gap: {gaps[1] or 0:.0f}h)" if gaps[0] else f"    Gaps:  0 ✅")
    print(f"    Vol<=0: {vol0}{' ⚠️' if vol0 else ' ✅'}")

conn.close()
print("\nDONE!")
