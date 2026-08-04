#!/usr/bin/env python3
"""Compare local vs server DB."""
import subprocess, os, hashlib

DB_LOCAL = r'D:\XNLH\quant\data\alpha_os.db'

# Local MD5
def md5_file(path):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(8192)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()

local_md5 = md5_file(DB_LOCAL)
local_size = os.path.getsize(DB_LOCAL)
print(f"Local DB:  {local_size:>10,} bytes  MD5={local_md5}")

# Server DB info
print("\nFetching server DB info...")
result = subprocess.run(
    ['ssh', '-i', os.path.expanduser('~/.ssh/xnlh-new'), 'ubuntu@43.160.193.84',
     'stat -c "%s" /opt/xnlh/data/alpha_os.db && md5sum /opt/xnlh/data/alpha_os.db'],
    capture_output=True, text=True, timeout=30
)
print(f"Server DB: {result.stdout.strip()}")
print(f"Stderr: {result.stderr.strip()}" if result.stderr.strip() else "")

# Server data range
print("\nFetching server data range...")
result = subprocess.run(
    ['ssh', '-i', os.path.expanduser('~/.ssh/xnlh-new'), 'ubuntu@43.160.193.84',
     '''python3 -c "
import sqlite3
conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
c = conn.cursor()
print('=== Server OHLCV ===')
c.execute('SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h GROUP BY symbol')
for r in c.fetchall():
    print(f'  {r[0]}: {r[1]} rows  {r[2]} -> {r[3]}')
print('=== Server OI ===')
c.execute('SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM open_interest GROUP BY symbol')
for r in c.fetchall():
    print(f'  {r[0]}: {r[1]} rows  {r[2]} -> {r[3]}')
conn.close()
"'''],
    capture_output=True, text=True, timeout=30
)
print(result.stdout)
if result.stderr.strip():
    print(f"Error: {result.stderr[:500]}")
