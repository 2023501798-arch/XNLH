#!/usr/bin/env python3
"""
Fix data gaps:
1. ZEC: 2025-06-01 ~ 2025-12-31 (214 days missing)
2. BTC: 2026-05-08 ~ 2026-05-31 (24 days missing)
3. volume=0 rows at 2024-10-28 20:00 (re-download)
All from Binance Vision futures klines.
"""
import requests, io, zipfile, csv, sqlite3, sys
from datetime import date, datetime, timedelta, timezone

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

BASE = 'https://data.binance.vision'
DB_PATH = '/opt/xnlh/data/alpha_os.db'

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
                if len(row) < 6:
                    continue
                if not row[0].isdigit():
                    continue
                ot = int(row[0])
                dt = datetime.fromtimestamp(ot / 1000, tz=timezone.utc)
                o, h, l, c, v = float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
                ts_iso = dt.strftime('%Y-%m-%dT%H:%M:%S')
                rows.append((ts_iso, o, h, l, c, v))
            return rows if rows else None
    except:
        return None

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()

# ============================================================
# 1. ZEC: 2025-06-01 ~ 2025-12-31
# ============================================================
print('=' * 70)
print('  1. ZEC gap: 2025-06-01 ~ 2025-12-31')
print('=' * 70)

GAPS = [
    ('ZEC', 'ZECUSDT', date(2025, 6, 1), date(2025, 12, 31)),
    ('BTC', 'BTCUSDT', date(2026, 5, 8), date(2026, 5, 31)),
]

for db_sym, bn_sym, start, end in GAPS:
    total_days = (end - start).days + 1
    print(f'\n  [{db_sym}] {bn_sym}: {start} to {end} ({total_days} days)')
    
    ok = miss = 0
    batch = []
    current = start
    
    while current <= end:
        data = fetch_klines(bn_sym, current)
        if data:
            for ts, o, h, l, c, v in data:
                batch.append((ts, db_sym, o, h, l, c, v))
            ok += 1
        else:
            miss += 1
        
        current += timedelta(days=1)
        
        if len(batch) >= 5000:
            cur.executemany(
                'INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?)',
                batch
            )
            conn.commit()
            print(f'    {current} | {ok+miss}/{total_days} ({(ok+miss)/total_days*100:.0f}%) ok={ok} miss={miss}')
            batch = []
    
    if batch:
        cur.executemany(
            'INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?)',
            batch
        )
        conn.commit()
    
    print(f'    DONE: ok={ok} miss={miss}')

# ============================================================
# 2. Fix volume=0 rows (re-download 2024-10-28)
# ============================================================
print(f'\n{"="*70}')
print('  2. Fix volume=0 at 2024-10-28')
print('=' * 70)

for db_sym, bn_sym in [('BTC', 'BTCUSDT'), ('ETH', 'ETHUSDT'), ('ZEC', 'ZECUSDT')]:
    data = fetch_klines(bn_sym, date(2024, 10, 28))
    if data:
        for ts, o, h, l, c, v in data:
            cur.execute(
                'INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?)',
                (ts, db_sym, o, h, l, c, v)
            )
        conn.commit()
        # Verify
        row = cur.execute("SELECT ts, volume FROM ohlcv_1h WHERE symbol=? AND ts='2024-10-28T20:00:00'", (db_sym,)).fetchone()
        if row:
            print(f'    {db_sym} 2024-10-28 20:00: volume={row[1]:.0f}')
    else:
        print(f'    {db_sym} 2024-10-28: download failed')

# ============================================================
# 3. Verify
# ============================================================
print(f'\n{"="*70}')
print('  3. Verification')
print('=' * 70)

for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    # OHLCV
    r = cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchone()
    
    # Check for gaps
    df_ts = pd.read_sql(f"SELECT ts FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", conn) if False else None
    
    # Use raw SQL to find gaps
    gaps = cur.execute(f"""
        WITH t1 AS (
            SELECT ts, 
                   LAG(ts) OVER (ORDER BY ts) as prev_ts
            FROM ohlcv_1h WHERE symbol='{sym}'
        )
        SELECT prev_ts, ts, 
               (julianday(ts) - julianday(prev_ts)) * 24 as gap_hours
        FROM t1 
        WHERE prev_ts IS NOT NULL 
          AND (julianday(ts) - julianday(prev_ts)) * 24 > 2
        ORDER BY ts
    """).fetchall()
    
    print(f'\n  {sym}: {r[0]} rows | {r[1]} → {r[2]}')
    if gaps:
        print(f'    Gaps (>2h):')
        for g in gaps:
            print(f'      {g[0]} → {g[1]} ({g[2]:.0f}h)')
    else:
        print(f'    No gaps!')
    
    # volume=0 check
    vol0 = cur.execute(f"SELECT COUNT(*) FROM ohlcv_1h WHERE symbol='{sym}' AND volume <= 0").fetchone()
    if vol0[0] > 0:
        print(f'    volume<=0: {vol0[0]} rows')
    else:
        print(f'    volume<=0: 0 ✅')

conn.close()
print(f'\nDONE!')
