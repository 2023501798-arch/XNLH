"""
Fetch BTC & ETH from Binance on Cloud and merge into semiconductor_data.db
"""
import subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'

REMOTE_SCRIPT = """# -*- coding: utf-8 -*-
import ccxt, sqlite3, time
from datetime import datetime, timezone
import pandas as pd

ex = ccxt.binance({'options': {'defaultType': 'future'}})
symbols = [('BTC', 'BTC/USDT:USDT'), ('ETH', 'ETH/USDT:USDT')]

db_path = '/opt/xnlh/data/semiconductor_data.db'
conn = sqlite3.connect(db_path)

for base, sym in symbols:
    print(f"Fetching 1H candles for {base} ({sym})...")
    try:
        ohlcv = ex.fetch_ohlcv(sym, timeframe='1h', limit=1000)
        rows = []
        for c in ohlcv:
            ts_iso = datetime.fromtimestamp(c[0]/1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
            rows.append((ts_iso, base, c[1], c[2], c[3], c[4], c[5]))
        conn.executemany('''
            INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', rows)
        conn.commit()
        print(f"  Saved {len(rows)} candles for {base}.")
    except Exception as e:
        print(f"  Error fetching {base}: {e}")

df = pd.read_sql("SELECT symbol, count(*) as count, min(ts) as min_ts, max(ts) as max_ts FROM ohlcv_1h GROUP BY symbol", conn)
print("\\nUpdated DB Summary:\\n", df.to_string())
conn.close()
"""

local_tmp = 'd:/XNLH/quant/scratch/remote_fetch_btc_eth.py'
with open(local_tmp, 'w', encoding='utf-8') as f:
    f.write(REMOTE_SCRIPT)

subprocess.run(['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no', 
                local_tmp, f'ubuntu@{SERVER}:/opt/xnlh/remote_fetch_btc_eth.py'], check=True)

subprocess.run(['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
                f'ubuntu@{SERVER}', '/opt/xnlh/.venv/bin/python /opt/xnlh/remote_fetch_btc_eth.py'], check=True)

local_db = 'd:/XNLH/data/semiconductor_data.db'
subprocess.run(['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no',
                f'ubuntu@{SERVER}:/opt/xnlh/data/semiconductor_data.db', local_db], check=True)

print("BTC & ETH Data sync completed!")
