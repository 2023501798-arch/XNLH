#!/usr/bin/env python3
"""
Download historical OHLCV (klines) from data.binance.vision SPOT endpoint.
Futures klines not available on data.binance.vision, but spot is (2020-2026).
HYPE only on futures — already has 1.2y of live data, skip.

URL: /data/spot/daily/klines/{SYMBOL}/1h/{SYMBOL}-1h-{YYYY-MM-DD}.zip
CSV columns: open_time(ms), open, high, low, close, volume, close_time, ...
"""
import requests, io, zipfile, csv, sqlite3, time, sys
from datetime import date, datetime, timedelta, timezone

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

BASE = 'https://data.binance.vision'
DB_PATH = '/opt/xnlh/data/alpha_os.db'
END_DATE = date(2025, 6, 1)

# HYPE not on spot — already has 1.2y live OHLCV
SYMBOLS = [
    ('BTC',  'BTCUSDT',  date(2021, 1, 1)),
    ('ETH',  'ETHUSDT',  date(2021, 1, 1)),
    ('ZEC',  'ZECUSDT',  date(2021, 1, 1)),
]


def fetch_klines(sym, d):
    """Download one day's 1h spot klines."""
    ds = d.strftime('%Y-%m-%d')
    url = f'{BASE}/data/spot/daily/klines/{sym}/1h/{sym}-1h-{ds}.zip'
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
print('Binance Vision SPOT OHLCV Download')
print(f'Period: 2021-01-01 to {END_DATE - timedelta(days=1)}')
print('=' * 70)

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

conn.close()
print(f'\nTotal imported: {total_imported}')
print('DONE!')
