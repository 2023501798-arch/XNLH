"""
Cleanly upload and run semiconductor data collector on cloud
"""
import subprocess, os

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'

REMOTE_SCRIPT = """# -*- coding: utf-8 -*-
import ccxt, sqlite3, time, os
from datetime import datetime, timezone
import pandas as pd

ex = ccxt.binance({'options': {'defaultType': 'future'}})
markets = ex.load_markets()

# Check all possible variations of SNDK, MU, SOXL, NVDA
target_bases = ['SNDK', 'MU', 'SOXL', 'NVDA']
matched_symbols = []
for m_id, m in markets.items():
    if m.get('base') in target_bases and m.get('quote') == 'USDT':
        matched_symbols.append((m['base'], m['symbol']))

print(f"Matched Target Markets on Binance Futures: {matched_symbols}")

db_path = '/opt/xnlh/data/semiconductor_data.db'
conn = sqlite3.connect(db_path)
conn.execute('''
    CREATE TABLE IF NOT EXISTS ohlcv_1h (
        ts TEXT NOT NULL,
        symbol TEXT NOT NULL,
        open REAL,
        high REAL,
        low REAL,
        close REAL,
        volume REAL,
        PRIMARY KEY (ts, symbol)
    )
''')
conn.commit()

for base, sym in matched_symbols:
    print(f"Fetching 1H candles for {base} ({sym})...")
    try:
        # Fetch 1500 1H candles
        ohlcv = ex.fetch_ohlcv(sym, timeframe='1h', limit=1500)
        print(f"  Got {len(ohlcv)} candles for {base}.")
        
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

print("\\n=== Summary of Ingested Semiconductor Data ===")
df = pd.read_sql("SELECT symbol, count(*) as total_candles, min(ts) as start_time_utc, max(ts) as end_time_utc FROM ohlcv_1h GROUP BY symbol", conn)
print(df.to_string())
conn.close()
"""

# Write script to temporary local file
local_tmp = 'd:/XNLH/quant/scratch/remote_semi_collector.py'
with open(local_tmp, 'w', encoding='utf-8') as f:
    f.write(REMOTE_SCRIPT)

print("1. Uploading collector script to cloud server via SCP...")
scp_cmd = ['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no', 
           local_tmp, f'ubuntu@{SERVER}:/opt/xnlh/remote_semi_collector.py']
subprocess.run(scp_cmd, check=True)

print("2. Executing collector on cloud server...")
ssh_cmd = ['ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
           f'ubuntu@{SERVER}', '/opt/xnlh/.venv/bin/python /opt/xnlh/remote_semi_collector.py']
res = subprocess.run(ssh_cmd, capture_output=True, text=True, timeout=60)
print("Remote Output:\n", res.stdout)
if res.stderr:
    print("Remote Err:\n", res.stderr)

print("3. Downloading semiconductor_data.db from cloud to local...")
local_db = 'd:/XNLH/data/semiconductor_data.db'
scp_down = ['scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no',
            f'ubuntu@{SERVER}:/opt/xnlh/data/semiconductor_data.db', local_db]
subprocess.run(scp_down, check=True)
print("Data download completed! Local DB saved to:", local_db)
