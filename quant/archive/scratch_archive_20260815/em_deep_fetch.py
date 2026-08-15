# -*- coding: utf-8 -*-
import sqlite3, time, json
from datetime import datetime, timedelta
import requests

S = requests.Session()
S.headers.update({'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0',
                  'Referer': 'https://quote.eastmoney.com/'})

DB = '/tmp/us_stocks_deep.db'
conn = sqlite3.connect(DB)
conn.execute('''CREATE TABLE IF NOT EXISTS ohlcv_1h (
    ts TEXT NOT NULL, symbol TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (ts, symbol))''')
conn.execute('''CREATE TABLE IF NOT EXISTS ohlcv_1d (
    ts TEXT NOT NULL, symbol TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (ts, symbol))''')

for name, secid in [('SNDK', '105.SNDK'), ('MU', '105.MU')]:
    # Try 1H with large lmt
    for klt, table, lmt in [('60', 'ohlcv_1h', 2000), ('101', 'ohlcv_1d', 500)]:
        url = (f'https://push2his.eastmoney.com/api/qt/stock/kline/get'
               f'?secid={secid}&klt={klt}&fqt=1&lmt={lmt}&end=20500101'
               f'&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58')
        for attempt in range(3):
            try:
                r = S.get(url, timeout=25)
                kl = (r.json().get('data') or {}).get('klines') or []
                break
            except Exception as e:
                print(f'{name} klt={klt} attempt {attempt+1}: {type(e).__name__}', flush=True)
                time.sleep(5)
        else:
            print(f'{name} klt={klt}: FAILED', flush=True)
            continue

        if not kl:
            print(f'{name} klt={klt}: empty', flush=True)
            continue

        rows = []
        for line in kl:
            p = line.split(',')
            bj = datetime.strptime(p[0], '%Y-%m-%d %H:%M')
            utc = (bj - timedelta(hours=8)).strftime('%Y-%m-%d %H:%M:%S')
            rows.append((utc, name, float(p[1]), float(p[3]), float(p[4]), float(p[2]), float(p[5])))

        conn.executemany(f'INSERT OR REPLACE INTO {table} VALUES (?,?,?,?,?,?,?)', rows)
        conn.commit()
        print(f'{name} klt={klt}: {len(rows)} bars | {rows[0][0]} .. {rows[-1][0]}', flush=True)
        time.sleep(2)

conn.close()
print('DONE', flush=True)
