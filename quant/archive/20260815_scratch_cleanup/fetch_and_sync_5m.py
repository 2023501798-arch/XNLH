"""
Fetch full 5M K-line history from Binance Futures and download to local.
========================================================================
Symbols: SNDK, SPCX, SOXL, NVDA, MU, ETH, BTC
Database: d:/XNLH/data/semiconductor_5m_data.db (table: ohlcv_5m)
"""
import subprocess, os, sys, time, sqlite3
from pathlib import Path

SSH_KEY = os.path.expanduser('~/.ssh/xnlh-new')
SERVER = '43.160.193.84'
PORT = '2222'

REMOTE_PULL_SCRIPT = """# -*- coding: utf-8 -*-
import urllib.request, json, sqlite3, time, os
from datetime import datetime, timezone

DB_PATH = '/opt/xnlh/data/semiconductor_5m_data.db'
os.makedirs('/opt/xnlh/data', exist_ok=True)
conn = sqlite3.connect(DB_PATH)
conn.execute('''
    CREATE TABLE IF NOT EXISTS ohlcv_5m (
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

SYMBOLS = [
    ('SNDK', 'SNDKUSDT'),
    ('SOXL', 'SOXLUSDT'),
    ('NVDA', 'NVDAUSDT'),
    ('MU',   'MUUSDT'),
    ('ETH',  'ETHUSDT'),
    ('BTC',  'BTCUSDT'),
]

for base, pair in SYMBOLS:
    print(f"=== Fetching 5M candles for {base} ({pair}) ===", flush=True)
    all_rows = []
    end_time = None
    
    # Fetch up to 30 pages (30 * 1000 = 30,000 5m bars = ~104 days = ~3.5 months)
    for page in range(35):
        url = f'https://fapi.binance.com/fapi/v1/klines?symbol={pair}&interval=5m&limit=1000'
        if end_time:
            url += f'&endTime={end_time}'
            
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())
                
            if not data or len(data) == 0:
                print(f"  Reached start of data for {base}.", flush=True)
                break
                
            for c in data:
                # c[0] is open time in ms
                ts_iso = datetime.fromtimestamp(c[0] / 1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
                all_rows.append((ts_iso, base, float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5])))
                
            end_time = data[0][0] - 1  # next page before earliest candle
            print(f"  Page {page+1}: got {len(data)} bars (earliest: {all_rows[-1][0]})", flush=True)
            
            if len(data) < 2:
                break
            time.sleep(0.1)
        except Exception as e:
            print(f"  Error on page {page+1}: {e}", flush=True)
            time.sleep(1)
            
    conn.executemany('''
        INSERT OR REPLACE INTO ohlcv_5m (ts, symbol, open, high, low, close, volume)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', all_rows)
    conn.commit()
    print(f"Saved {len(all_rows)} 5M bars for {base}.\\n", flush=True)

# Also check OKX for SPCX
try:
    print("=== Fetching SPCX from OKX ===", flush=True)
    spcx_rows = []
    after = None
    for page in range(25):
        url = 'https://www.okx.com/api/v5/market/candles?instId=SPCX-USDT&bar=5m&limit=100'
        if after:
            url += f'&after={after}'
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=10) as resp:
            res_json = json.loads(resp.read().decode())
            data = res_json.get('data', [])
        if not data:
            break
        for c in data:
            ts_iso = datetime.fromtimestamp(int(c[0])/1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
            spcx_rows.append((ts_iso, 'SPCX', float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5])))
        after = data[-1][0]
        time.sleep(0.1)
    if spcx_rows:
        conn.executemany('INSERT OR REPLACE INTO ohlcv_5m VALUES (?,?,?,?,?,?,?)', spcx_rows)
        conn.commit()
        print(f"Saved {len(spcx_rows)} 5M bars for SPCX from OKX.\\n", flush=True)
except Exception as e:
    print(f"Error fetching SPCX from OKX: {e}", flush=True)

cur = conn.cursor()
cur.execute("SELECT symbol, count(*), min(ts), max(ts) FROM ohlcv_5m GROUP BY symbol")
for row in cur.fetchall():
    print(f"Symbol: {row[0]:6s} | Count: {row[1]:6d} bars | {row[2]} ~ {row[3]}")
conn.close()
"""

print("1. Uploading remote fetcher script to cloud server...")
upload_res = subprocess.run([
    'ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
    f'ubuntu@{SERVER}', "cat << 'EOF' > /tmp/fetch_5m.py\n" + REMOTE_PULL_SCRIPT + "\nEOF"
], capture_output=True, text=True)
if upload_res.returncode != 0:
    print("Upload failed:", upload_res.stderr)
    sys.exit(1)

print("2. Running 5M data ingestion on cloud server...")
run_res = subprocess.run([
    'ssh', '-i', SSH_KEY, '-p', PORT, '-o', 'StrictHostKeyChecking=no',
    f'ubuntu@{SERVER}', 'python3 /tmp/fetch_5m.py'
], capture_output=True, text=True, timeout=120)
print(run_res.stdout)
if run_res.stderr:
    print("Errors:", run_res.stderr)

print("3. Downloading semiconductor_5m_data.db from cloud to local...")
local_db = 'd:/XNLH/data/semiconductor_5m_data.db'
scp_res = subprocess.run([
    'scp', '-i', SSH_KEY, '-P', PORT, '-o', 'StrictHostKeyChecking=no',
    f'ubuntu@{SERVER}:/opt/xnlh/data/semiconductor_5m_data.db', local_db
], capture_output=True, text=True, timeout=60)
print("SCP Result code:", scp_res.returncode)

# Verify local DB
con = sqlite3.connect(local_db)
cur = con.cursor()
cur.execute("SELECT symbol, count(*), min(ts), max(ts) FROM ohlcv_5m GROUP BY symbol")
print("\n=== Local 5M Database Ingested Summary ===")
for r in cur.fetchall():
    print(f"  {r[0]:6s} | {r[1]:6d} bars | {r[2]} ~ {r[3]}")
con.close()
