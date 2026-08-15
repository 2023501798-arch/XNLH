import sys, io, zipfile, csv, sqlite3, requests
from datetime import date, datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.stdout.reconfigure(encoding='utf-8')

BASE = 'https://data.binance.vision'
DB_PATH = 'D:/XNLH/data/alpha_os.db'
END_DATE = date.today()
START_DATE = date(2025, 5, 1)

def fetch_monthly(ym):
    url = f'{BASE}/data/futures/um/monthly/klines/HYPEUSDT/1h/HYPEUSDT-1h-{ym}.zip'
    try:
        r = requests.get(url, timeout=15)
        if r.status_code != 200 or len(r.content) < 100:
            return None
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        with zf.open(zf.namelist()[0]) as f:
            rows = []
            for row in csv.reader(io.TextIOWrapper(f, encoding='utf-8')):
                if len(row) < 6 or row[0] == 'open_time':
                    continue
                ot = int(row[0])
                dt = datetime.fromtimestamp(ot / 1000, tz=timezone.utc)
                o, h, l, c, v = float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
                ts_iso = dt.strftime('%Y-%m-%dT%H:%M:%S')
                rows.append((ts_iso, 'HYPE', o, h, l, c, v))
            return rows
    except Exception:
        return None

def fetch_daily(d):
    ds = d.strftime('%Y-%m-%d')
    url = f'{BASE}/data/futures/um/daily/klines/HYPEUSDT/1h/HYPEUSDT-1h-{ds}.zip'
    try:
        r = requests.get(url, timeout=15)
        if r.status_code != 200 or len(r.content) < 100:
            return None
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        with zf.open(zf.namelist()[0]) as f:
            rows = []
            for row in csv.reader(io.TextIOWrapper(f, encoding='utf-8')):
                if len(row) < 6 or row[0] == 'open_time':
                    continue
                ot = int(row[0])
                dt = datetime.fromtimestamp(ot / 1000, tz=timezone.utc)
                o, h, l, c, v = float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
                ts_iso = dt.strftime('%Y-%m-%dT%H:%M:%S')
                rows.append((ts_iso, 'HYPE', o, h, l, c, v))
            return rows
    except Exception:
        return None

# Generate month list
months = []
y, m = START_DATE.year, START_DATE.month
current_month_start = date(END_DATE.year, END_DATE.month, 1)
while (y, m) < (END_DATE.year, END_DATE.month):
    months.append(f'{y}-{m:02d}')
    m += 1
    if m > 12:
        m = 1
        y += 1

print(f"Downloading HYPE monthly K-lines: {months}...")
batch = []
with ThreadPoolExecutor(max_workers=8) as pool:
    futures = {pool.submit(fetch_monthly, ym): ym for ym in months}
    for f in as_completed(futures):
        res = f.result()
        if res:
            batch.extend(res)

print(f"Downloading HYPE daily K-lines for current month...")
curr = current_month_start
while curr <= END_DATE:
    res = fetch_daily(curr)
    if res:
        batch.extend(res)
    curr += timedelta(days=1)

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()
if batch:
    cur.executemany("INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)", batch)
    conn.commit()
    print(f"✓ 成功导入 {len(batch)} 条 HYPE 纯合约 1H K 线！")

print("\n" + "=" * 88)
print("  【全系统 4 标的最终数据资产核验】")
print("=" * 88)
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    c_k = cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchone()
    c_o = cur.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM open_interest WHERE symbol=?", (sym,)).fetchone()
    print(f"  {sym:<6} | 1H K线: {c_k[0]:>6,} 行 ({str(c_k[1])[:10]} -> {str(c_k[2])[:10]}) | 1H OI: {c_o[0]:>6,} 行 ({str(c_o[1])[:10]} -> {str(c_o[2])[:10]})")

conn.close()
