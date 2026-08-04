#!/usr/bin/env python3
"""Compare historical data between local and server DB."""
import subprocess, os, sqlite3, hashlib

DB_LOCAL = r'D:\XNLH\quant\data\alpha_os.db'

# Get local data hash for backtest range
conn = sqlite3.connect(DB_LOCAL)
c = conn.cursor()

print("=== Local DB: Data hash for 2025-06-01 to 2026-07-31 ===")

for table in ['ohlcv_1h', 'open_interest']:
    for sym in ['BTC', 'HYPE', 'ZEC']:
        c.execute(f"""
            SELECT ts, open, high, low, close, volume 
            FROM {table} 
            WHERE symbol='{sym}' AND ts >= '2025-06-01' AND ts <= '2026-07-31'
            ORDER BY ts
        """ if table == 'ohlcv_1h' else f"""
            SELECT ts, oi_value
            FROM {table}
            WHERE symbol='{sym}' AND ts >= '2025-06-01' AND ts <= '2026-07-31'
            ORDER BY ts
        """)
        rows = c.fetchall()
        # Hash the data
        data_str = str(rows).encode()
        h = hashlib.md5(data_str).hexdigest()
        print(f"  {table:>15} {sym:>5}: {len(rows):>6} rows  MD5={h}")

conn.close()

# Get server data hash for same range
print("\n=== Server DB: Data hash for 2025-06-01 to 2026-07-31 ===")
result = subprocess.run(
    ['ssh', '-i', os.path.expanduser('~/.ssh/xnlh-new'), 'ubuntu@43.160.193.84',
     '''python3 -c "
import sqlite3, hashlib
conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
c = conn.cursor()
for table in ['ohlcv_1h', 'open_interest']:
    for sym in ['BTC', 'HYPE', 'ZEC']:
        if table == 'ohlcv_1h':
            c.execute(f\\\"SELECT ts, open, high, low, close, volume FROM {table} WHERE symbol='{sym}' AND ts >= '2025-06-01' AND ts <= '2026-07-31' ORDER BY ts\\\")
        else:
            c.execute(f\\\"SELECT ts, oi_value FROM {table} WHERE symbol='{sym}' AND ts >= '2025-06-01' AND ts <= '2026-07-31' ORDER BY ts\\\")
        rows = c.fetchall()
        data_str = str(rows).encode()
        h = hashlib.md5(data_str).hexdigest()
        print(f'  {table:>15} {sym:>5}: {len(rows):>6} rows  MD5={h}')
conn.close()
"'''],
    capture_output=True, text=True, timeout=60
)
print(result.stdout)
if result.stderr.strip():
    print(f"Error: {result.stderr[:500]}")
