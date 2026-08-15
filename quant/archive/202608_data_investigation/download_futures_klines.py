#!/usr/bin/env python3
"""
Download FUTURES klines from data.binance.vision (correct URL format!)
URL: /data/futures/um/daily/klines/{SYMBOL}/1h/{SYMBOL}-1h-{YYYY-MM-DD}.zip

Replace spot data with futures data for BTC/ETH/ZEC.
HYPE already has futures data (from live collection), skip.
"""
import requests, io, zipfile, csv, sqlite3, sys
from datetime import date, datetime, timedelta, timezone

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

BASE = 'https://data.binance.vision'
DB_PATH = '/opt/xnlh/data/alpha_os.db'
END_DATE = date(2025, 6, 1)  # Stop before live futures data

SYMBOLS = [
    ('BTC',  'BTCUSDT',  date(2021, 1, 1)),
    ('ETH',  'ETHUSDT',  date(2021, 1, 1)),
    ('ZEC',  'ZECUSDT',  date(2021, 1, 1)),
]


def fetch_klines(sym, d):
    """Download one day's 1h FUTURES klines."""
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
                # Skip header row (open_time, open, high, ...)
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

print('=' * 70)
print('Binance Vision FUTURES klines download')
print(f'Period: 2021-01-01 to {END_DATE - timedelta(days=1)}')
print('=' * 70)

# First, delete old spot data for these symbols (before END_DATE)
print('\nDeleting old (spot) OHLCV data before replacement...')
for db_sym, _, _ in SYMBOLS:
    cur.execute(f"DELETE FROM ohlcv_1h WHERE symbol=? AND ts < '{END_DATE.strftime('%Y-%m-%d')}'", (db_sym,))
    print(f'  {db_sym}: deleted {cur.rowcount} rows')
conn.commit()

print('\n--- BEFORE ---')
for db_sym, _, _ in SYMBOLS:
    cur.execute('SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?', (db_sym,))
    r = cur.fetchone()
    print(f'  {db_sym}: {r[0]} rows | {r[1]} -> {r[2]}')

total_imported = 0

for db_sym, bn_sym, start in SYMBOLS:
    end = min(END_DATE - timedelta(days=1), date.today())
    total_days = (end - start).days + 1
    print(f'\n[{db_sym}] {bn_sym}: {start} to {end} ({total_days} days)')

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
            total_imported += len(batch)
            print(f'  {current} | {ok+miss}/{total_days} ({(ok+miss)/total_days*100:.0f}%) ok={ok} miss={miss}')
            batch = []

    if batch:
        cur.executemany(
            'INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?)',
            batch
        )
        conn.commit()
        total_imported += len(batch)

    print(f'  DONE: ok={ok} miss={miss}')

print('\n--- AFTER ---')
for db_sym, _, _ in SYMBOLS:
    cur.execute('SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?', (db_sym,))
    r = cur.fetchone()
    cur.execute("SELECT substr(ts,1,4) as y, COUNT(*) FROM ohlcv_1h WHERE symbol=? GROUP BY y ORDER BY y", (db_sym,))
    yearly = cur.fetchall()
    print(f'  {db_sym}: {r[0]} rows | {r[1]} -> {r[2]}')
    for y, c in yearly:
        print(f'    {y}: {c} rows')

# Verify: check volume magnitude (futures should be much higher than spot)
print('\n--- Volume check (futures vs spot) ---')
for db_sym, _, _ in SYMBOLS:
    cur.execute("SELECT AVG(volume) FROM ohlcv_1h WHERE symbol=? AND ts LIKE '2024-01%'", (db_sym,))
    avg_vol = cur.fetchone()[0]
    print(f'  {db_sym} 2024-01 avg volume: {avg_vol:,.0f}')

conn.close()
print(f'\nTotal imported: {total_imported}')
print('DONE!')
