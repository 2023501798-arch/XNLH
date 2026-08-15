"""Fetch SNDK/MU daily data via cloud server (no proxy needed)."""
import subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'

REMOTE_SCRIPT = r"""# -*- coding: utf-8 -*-
import yfinance as yf
import sqlite3, json

DB = '/tmp/us_stocks_daily.db'
conn = sqlite3.connect(DB)
conn.execute('''CREATE TABLE IF NOT EXISTS ohlcv_1d (
    ts TEXT NOT NULL, symbol TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (ts, symbol))''')

for sym in ['SNDK', 'MU']:
    try:
        df = yf.download(sym, start='2026-01-01', end='2026-08-15',
                         interval='1d', progress=False, auto_adjust=True)
        if df.empty:
            print(f'{sym}: empty', flush=True)
            continue
        df = df.reset_index()
        rows = []
        for _, r in df.iterrows():
            ts = str(r['Date'])[:10] + ' 00:00:00'
            rows.append((ts, sym, float(r['Open']), float(r['High']),
                         float(r['Low']), float(r['Close']), float(r['Volume'])))
        conn.executemany('INSERT OR REPLACE INTO ohlcv_1d VALUES (?,?,?,?,?,?,?)', rows)
        conn.commit()
        print(f'{sym}: {len(rows)} daily bars | {rows[0][0][:10]} .. {rows[-1][0][:10]}', flush=True)
        print(f'  price: {rows[0][4]:.2f} -> {rows[-1][4]:.2f}', flush=True)
    except Exception as e:
        print(f'{sym}: {type(e).__name__}: {e}', flush=True)

conn.close()
print('DONE', flush=True)
"""

local_tmp = 'd:/XNLH/quant/scratch/yf_daily_fetch.py'
with open(local_tmp, 'w', encoding='utf-8') as f:
    f.write(REMOTE_SCRIPT)

print("1. Uploading to cloud...")
scp_cmd = ['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no',
           local_tmp, f'ubuntu@{SERVER}:/tmp/yf_daily_fetch.py']
subprocess.run(scp_cmd, check=True)

print("2. Running on cloud...")
ssh_cmd = ['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
           f'ubuntu@{SERVER}', '/opt/xnlh/.venv/bin/python /tmp/yf_daily_fetch.py']
res = subprocess.run(ssh_cmd, capture_output=True, text=True, timeout=120)
print("Remote Output:")
print(res.stdout)
if res.stderr:
    print("Remote Err:", res.stderr[:500])

print("3. Downloading...")
local_db = 'd:/XNLH/data/us_stocks_daily.db'
scp_down = ['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no',
            f'ubuntu@{SERVER}:/tmp/us_stocks_daily.db', local_db]
subprocess.run(scp_down, check=True)
print("Done!")
