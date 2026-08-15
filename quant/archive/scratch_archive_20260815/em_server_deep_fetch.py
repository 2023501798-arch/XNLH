"""Fetch deeper SNDK/MU history from EastMoney via cloud server."""
import subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'

REMOTE_SCRIPT = r"""# -*- coding: utf-8 -*-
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
"""

local_tmp = 'd:/XNLH/quant/scratch/em_deep_fetch.py'
with open(local_tmp, 'w', encoding='utf-8') as f:
    f.write(REMOTE_SCRIPT)

print("1. Uploading to cloud...")
scp_cmd = ['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no',
           local_tmp, f'ubuntu@{SERVER}:/opt/xnlh/em_deep_fetch.py']
subprocess.run(scp_cmd, check=True)

print("2. Running on cloud...")
ssh_cmd = ['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
           f'ubuntu@{SERVER}', '/opt/xnlh/.venv/bin/python /opt/xnlh/em_deep_fetch.py']
res = subprocess.run(ssh_cmd, capture_output=True, text=True, timeout=120)
print("Remote Output:")
print(res.stdout)
if res.stderr:
    print("Remote Err:", res.stderr[:500])

print("3. Downloading us_stocks.db...")
local_db = 'd:/XNLH/data/us_stocks.db'
scp_down = ['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no',
            f'ubuntu@{SERVER}:/tmp/us_stocks_deep.db', local_db]
subprocess.run(scp_down, check=True)
print("Done! Local DB updated.")
