"""Parallel multi-source US stock data fetcher — try all sources at once."""
import subprocess, os, sys, sqlite3, time, json
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.stdout.reconfigure(encoding='utf-8')
SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'
PROXY = 'http://127.0.0.1:10808'
DB_LOCAL = r'd:/XNLH/data/us_stocks.db'

results = {}

# ---- Source 1: EastMoney via cloud (1H + daily) ----
def fetch_eastmoney_cloud():
    remote = r"""# -*- coding: utf-8 -*-
import requests, sqlite3, time
from datetime import datetime, timedelta
DB = '/tmp/em_deep.db'
conn = sqlite3.connect(DB)
conn.execute('CREATE TABLE IF NOT EXISTS ohlcv_1d (ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, PRIMARY KEY(ts,symbol))')
S = requests.Session()
S.headers.update({'User-Agent':'Mozilla/5.0 Chrome/120','Referer':'https://quote.eastmoney.com/'})
for name, secid in [('SNDK','105.SNDK'),('MU','105.MU')]:
    for klt, label in [('101','1d')]:
        url = f'https://push2his.eastmoney.com/api/qt/stock/kline/get?secid={secid}&klt={klt}&fqt=1&lmt=500&end=20500101&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58'
        for att in range(3):
            try:
                r = S.get(url, timeout=20); kl = (r.json().get('data') or {}).get('klines') or []; break
            except Exception as e: time.sleep(3)
        else: print(f'{name} {label}: FAILED'); continue
        rows = []
        for line in kl:
            p = line.split(',')
            bj = datetime.strptime(p[0], '%Y-%m-%d %H:%M')
            utc = (bj - timedelta(hours=8)).strftime('%Y-%m-%d %H:%M:%S')
            rows.append((utc, name, float(p[1]), float(p[3]), float(p[4]), float(p[2]), float(p[5])))
        conn.executemany(f'INSERT OR REPLACE INTO ohlcv_1d VALUES (?,?,?,?,?,?,?)', rows)
        conn.commit()
        print(f'{name} {label}: {len(rows)} bars | {rows[0][0][:10]}..{rows[-1][0][:10]}', flush=True)
conn.close()
print('EM_DONE', flush=True)
"""
    tmp = '/tmp/em_cloud_fetch.py'
    with open(tmp, 'w') as f: f.write(remote)
    subprocess.run(['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no',
                    tmp, f'ubuntu@{SERVER}:/tmp/em_cloud_fetch.py'], check=True, capture_output=True)
    res = subprocess.run(['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
                          f'ubuntu@{SERVER}', '/opt/xnlh/.venv/bin/python /tmp/em_cloud_fetch.py'],
                         capture_output=True, text=True, timeout=90)
    subprocess.run(['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no',
                    f'ubuntu@{SERVER}:/tmp/em_deep.db', '/tmp/em_deep.db'], capture_output=True)
    return f"EastMoney:\n{res.stdout}{res.stderr[:200]}"

# ---- Source 2: yfinance via cloud (daily, with delay) ----
def fetch_yfinance_cloud():
    remote = r"""# -*- coding: utf-8 -*-
import yfinance as yf, sqlite3, time
DB = '/tmp/yf_daily.db'
conn = sqlite3.connect(DB)
conn.execute('CREATE TABLE IF NOT EXISTS ohlcv_1d (ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, PRIMARY KEY(ts,symbol))')
for sym in ['SNDK','MU']:
    for att in range(3):
        try:
            df = yf.download(sym, start='2026-01-01', end='2026-08-15', interval='1d', progress=False, auto_adjust=True)
            if not df.empty: break
            time.sleep(10)
        except Exception as e:
            print(f'{sym} att{att}: {e}', flush=True); time.sleep(15)
    if df.empty: print(f'{sym}: empty', flush=True); continue
    df = df.reset_index(); rows = []
    for _, r in df.iterrows():
        ts = str(r['Date'])[:10] + ' 00:00:00'
        rows.append((ts, sym, float(r['Open']), float(r['High']), float(r['Low']), float(r['Close']), float(r['Volume'])))
    conn.executemany('INSERT OR REPLACE INTO ohlcv_1d VALUES (?,?,?,?,?,?,?)', rows)
    conn.commit()
    print(f'{sym}: {len(rows)} bars | {rows[0][0][:10]}..{rows[-1][0][:10]}', flush=True)
conn.close()
print('YF_DONE', flush=True)
"""
    tmp = '/tmp/yf_cloud_fetch.py'
    with open(tmp, 'w') as f: f.write(remote)
    subprocess.run(['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no',
                    tmp, f'ubuntu@{SERVER}:/tmp/yf_cloud_fetch.py'], check=True, capture_output=True)
    res = subprocess.run(['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
                          f'ubuntu@{SERVER}', '/opt/xnlh/.venv/bin/python /tmp/yf_cloud_fetch.py'],
                         capture_output=True, text=True, timeout=120)
    subprocess.run(['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no',
                    f'ubuntu@{SERVER}:/tmp/yf_daily.db', '/tmp/yf_daily.db'], capture_output=True)
    return f"yfinance:\n{res.stdout}{res.stderr[:200]}"

# ---- Source 3: Stooq via cloud (daily CSV) ----
def fetch_stooq_cloud():
    remote = r"""# -*- coding: utf-8 -*-
import requests, sqlite3, io, csv
DB = '/tmp/stooq_daily.db'
conn = sqlite3.connect(DB)
conn.execute('CREATE TABLE IF NOT EXISTS ohlcv_1d (ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, PRIMARY KEY(ts,symbol))')
# Stooq uses lowercase ticker for US stocks
for sym, ticker in [('SNDK','sndk.us'),('MU','mu.us')]:
    try:
        url = f'https://stooq.com/q/d/l/?s={ticker}&i=d'
        r = requests.get(url, timeout=20, headers={'User-Agent':'Mozilla/5.0'})
        if r.status_code != 200 or len(r.text) < 50:
            print(f'{sym}: HTTP {r.status_code} body={r.text[:50]}', flush=True)
            continue
        reader = csv.DictReader(io.StringIO(r.text))
        rows = []
        for row in reader:
            try:
                d = row['Date']
                ts = f'{d} 00:00:00'
                rows.append((ts, sym, float(row['Open']), float(row['High']), float(row['Low']), float(row['Close']), float(row.get('Volume',0))))
            except: continue
        # Filter to 2026 only
        rows = [r for r in rows if r[0].startswith('2026')]
        conn.executemany('INSERT OR REPLACE INTO ohlcv_1d VALUES (?,?,?,?,?,?,?)', rows)
        conn.commit()
        print(f'{sym}: {len(rows)} daily bars (2026) | {rows[0][0][:10]}..{rows[-1][0][:10]}', flush=True)
    except Exception as e:
        print(f'{sym}: {type(e).__name__}: {e}', flush=True)
conn.close()
print('STOOQ_DONE', flush=True)
"""
    tmp = '/tmp/stooq_fetch.py'
    with open(tmp, 'w') as f: f.write(remote)
    subprocess.run(['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no',
                    tmp, f'ubuntu@{SERVER}:/tmp/stooq_fetch.py'], check=True, capture_output=True)
    res = subprocess.run(['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
                          f'ubuntu@{SERVER}', '/opt/xnlh/.venv/bin/python /tmp/stooq_fetch.py'],
                         capture_output=True, text=True, timeout=90)
    subprocess.run(['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no',
                    f'ubuntu@{SERVER}:/tmp/stooq_daily.db', '/tmp/stooq_daily.db'], capture_output=True)
    return f"Stooq:\n{res.stdout}{res.stderr[:200]}"

# ---- Source 4: Binance deeper BTC/ETH (control — already works) ----
def fetch_binance_deep():
    import ccxt
    from datetime import datetime, timezone
    ex = ccxt.binance({'options': {'defaultType': 'future'},
                       'proxies': {'http': PROXY, 'https': PROXY}, 'timeout': 30000})
    ex.load_markets()
    conn = sqlite3.connect(DB_LOCAL)
    conn.execute('CREATE TABLE IF NOT EXISTS ohlcv_1d (ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, PRIMARY KEY(ts,symbol))')
    for base in ['BTC']:
        sym = f'{base}/USDT:USDT'
        all_rows = []
        earliest = None
        for page in range(10):
            params = {'limit': 1000}
            if earliest: params['endTime'] = earliest - 1
            ohlcv = ex.fetch_ohlcv(sym, timeframe='1d', params=params)
            if not ohlcv: break
            for c in ohlcv:
                ts = datetime.fromtimestamp(c[0]/1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
                all_rows.append((ts, base, c[1], c[2], c[3], c[4], c[5]))
            earliest = ohlcv[0][0]
            if len(ohlcv) < 2: break
        conn.executemany('INSERT OR REPLACE INTO ohlcv_1d VALUES (?,?,?,?,?,?,?)', all_rows)
        conn.commit()
        uniq = sorted(set(r[0] for r in all_rows))
        conn.close()
        return f"Binance BTC daily: {len(uniq)} bars | {uniq[0][:10]}..{uniq[-1][:10]}"

# ---- Run all in parallel ----
print("Launching 4 data sources in parallel...\n")
with ThreadPoolExecutor(max_workers=4) as pool:
    futures = {
        pool.submit(fetch_eastmoney_cloud): 'EastMoney',
        pool.submit(fetch_yfinance_cloud): 'yfinance',
        pool.submit(fetch_stooq_cloud): 'Stooq',
        pool.submit(fetch_binance_deep): 'Binance',
    }
    for fut in as_completed(futures):
        name = futures[fut]
        try:
            result = fut.result()
            print(f"=== {name} ===\n{result}\n")
            results[name] = result
        except Exception as e:
            print(f"=== {name} ===\nFAILED: {type(e).__name__}: {e}\n")
            results[name] = f"FAILED: {e}"

# ---- Merge any downloaded data into local DB ----
print("\n=== Merging downloaded data ===")
conn = sqlite3.connect(DB_LOCAL)
for tmp_db, label in [('/tmp/em_deep.db', 'EastMoney'), ('/tmp/yf_daily.db', 'yfinance'), ('/tmp/stooq_daily.db', 'Stooq')]:
    if os.path.exists(tmp_db):
        try:
            tmp_conn = sqlite3.connect(tmp_db)
            rows = tmp_conn.execute('SELECT * FROM ohlcv_1d').fetchall()
            conn.executemany('INSERT OR REPLACE INTO ohlcv_1d VALUES (?,?,?,?,?,?,?)', rows)
            conn.commit()
            tmp_conn.close()
            print(f"  {label}: merged {len(rows)} rows")
        except Exception as e:
            print(f"  {label}: merge error {e}")
    else:
        print(f"  {label}: no data file")

# Final summary
print("\n=== Final us_stocks.db daily coverage ===")
for row in conn.execute('SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1d GROUP BY symbol'):
    print(f"  {row[0]}: {row[1]} bars | {row[2][:10]} .. {row[3][:10]}")
conn.close()
