"""Fetch & store real US stock 1h klines from EastMoney into us_stocks.db (UTC)."""
import sys, sqlite3, json
from datetime import datetime, timedelta
sys.stdout.reconfigure(encoding='utf-8')
import requests

S = requests.Session()
S.trust_env = False
S.headers.update({'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0',
                  'Referer': 'https://quote.eastmoney.com/'})
URL = ('https://push2his.eastmoney.com/api/qt/stock/kline/get'
       '?secid={secid}&klt=60&fqt=1&lmt={lmt}&end=20500101'
       '&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58')

DB = r'd:/XNLH/data/us_stocks.db'
conn = sqlite3.connect(DB)
conn.execute('''CREATE TABLE IF NOT EXISTS ohlcv_1h (
    ts TEXT NOT NULL, symbol TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (ts, symbol))''')

import time as _time

for name, secid in [('SNDK', '105.SNDK'), ('MU', '105.MU'), ('NVDA', '105.NVDA'), ('SOXL', '107.SOXL')]:
    for attempt in range(3):
        try:
            r = S.get(URL.format(secid=secid, lmt=500), timeout=25)
            data = (r.json().get('data') or {})
            kl = data.get('klines') or []
            break
        except Exception as e:
            print(f'{name} attempt {attempt+1} fail: {type(e).__name__}, retrying...')
            _time.sleep(5)
    else:
        print(f'{name}: FAILED')
        continue
    rows = []
    for line in kl:
        p = line.split(',')
        bj = datetime.strptime(p[0], '%Y-%m-%d %H:%M')
        utc = (bj - timedelta(hours=8)).strftime('%Y-%m-%d %H:%M:%S')
        rows.append((utc, name, float(p[1]), float(p[3]), float(p[4]), float(p[2]), float(p[5])))
    conn.executemany('INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', rows)
    conn.commit()
    hrs = sorted({u[11:13] for u, *_ in rows})
    print(f'{name}: {len(rows)} bars | {rows[0][0]} .. {rows[-1][0]} | hours(UTC)={hrs[0]}-{hrs[-1]}')

conn.close()
print('DONE')
