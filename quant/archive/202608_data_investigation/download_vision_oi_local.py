#!/usr/bin/env python3
"""
Download ALL historical OI data from data.binance.vision to local CSV.
Clean rewrite: no resume logic, always fresh download.
"""
import requests, io, zipfile, csv, time, sys, os
from datetime import date, datetime, timedelta
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

BASE = 'https://data.binance.vision'
OUT_DIR = Path(__file__).parent.parent / 'data' / 'oi_full'
OUT_DIR.mkdir(parents=True, exist_ok=True)

SYMBOLS = [
    ('BTC',  'BTCUSDT',  date(2021, 1, 1)),
    ('ETH',  'ETHUSDT',  date(2021, 1, 1)),
    ('ZEC',  'ZECUSDT',  date(2021, 1, 1)),
    ('HYPE', 'HYPEUSDT', date(2025, 5, 30)),
]

END_DATE = date(2025, 6, 1)  # Stop before live data starts


def fetch_day(sym, d):
    """Download one day, return list of (datetime, oi_token, oi_value) or None."""
    ds = d.strftime('%Y-%m-%d')
    url = f'{BASE}/data/futures/um/daily/metrics/{sym}/{sym}-metrics-{ds}.zip'
    try:
        r = requests.get(url, timeout=30)
        if r.status_code != 200 or len(r.content) < 100:
            return None
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        fname = f'{sym}-metrics-{ds}.csv'
        if fname not in zf.namelist():
            fname = zf.namelist()[0]
        # zf.open returns bytes, need TextIOWrapper for csv.DictReader
        import io as _io
        with zf.open(fname) as f:
            text_f = _io.TextIOWrapper(f, encoding='utf-8')
            rows = []
            for row in csv.DictReader(text_f):
                ct = row.get('create_time', '')
                if not ct:
                    continue
                dt = datetime.strptime(ct, '%Y-%m-%d %H:%M:%S')
                ot = float(row.get('sum_open_interest', 0))
                ov = float(row.get('sum_open_interest_value', 0))
                if ov > 0:
                    rows.append((dt, ot, ov))
            return rows if rows else None
    except Exception as e:
        return None


def to_hourly(rows_5m):
    """Aggregate 5-min to 1-hour, take last value per hour."""
    h = {}
    for dt, ot, ov in rows_5m:
        hd = dt.replace(minute=0, second=0, microsecond=0)
        h[hd] = (ot, ov)
    return [(dt, ot, ov) for dt, (ot, ov) in sorted(h.items())]


print('=' * 70)
print(f'Binance Vision OI Download — Local')
print(f'Output: {OUT_DIR}')
print(f'Period: 2021-01-01 to {END_DATE}')
print('=' * 70)

for db_sym, bn_sym, start in SYMBOLS:
    end = min(END_DATE - timedelta(days=1), date.today())
    out = OUT_DIR / f'{db_sym}_oi_1h.csv'
    
    total_days = (end - start).days + 1
    print(f'\n[{db_sym}] {bn_sym}: {start} to {end} ({total_days} days)')
    
    f = open(out, 'w', encoding='utf-8', newline='')
    w = csv.writer(f)
    w.writerow(['ts', 'symbol', 'oi', 'oi_value'])
    
    cur = start
    ok = 0
    miss = 0
    rows = 0
    
    while cur <= end:
        data = fetch_day(bn_sym, cur)
        if data:
            hourly = to_hourly(data)
            for dt, ot, ov in hourly:
                w.writerow([dt.strftime('%Y-%m-%dT%H:%M:%S'), db_sym, ot, ov])
                rows += 1
            ok += 1
        else:
            miss += 1
        
        cur += timedelta(days=1)
        
        if (ok + miss) % 20 == 0:
            pct = (ok + miss) / total_days * 100
            print(f'  {cur} | {ok+miss}/{total_days} ({pct:.0f}%) ok={ok} miss={miss} rows={rows}')
            f.flush()
    
    f.close()
    print(f'  DONE: ok={ok} miss={miss} rows={rows} -> {out.name}')

print('\n' + '=' * 70)
print('ALL DONE')
print('=' * 70)

# Summary
for db_sym, _, _ in SYMBOLS:
    out = OUT_DIR / f'{db_sym}_oi_1h.csv'
    if out.exists():
        with open(out, encoding='utf-8') as f:
            count = sum(1 for _ in f) - 1
        print(f'  {db_sym}: {count} rows')
