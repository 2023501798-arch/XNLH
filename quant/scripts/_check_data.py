#!/usr/bin/env python3
"""Check local DB data integrity and compare with server."""
import sqlite3
import os

DB = r'D:\XNLH\quant\data\alpha_os.db'

print(f"DB exists: {os.path.exists(DB)}")
print(f"DB size: {os.path.getsize(DB) / 1024 / 1024:.1f} MB")

conn = sqlite3.connect(DB)
c = conn.cursor()

print("\n=== OHLCV 1H ===")
c.execute("SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h GROUP BY symbol")
for r in c.fetchall():
    print(f"  {r[0]:>6}: {r[1]:>6} rows  {r[2]}  ->  {r[3]}")

print("\n=== OPEN INTEREST ===")
c.execute("SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM open_interest GROUP BY symbol")
for r in c.fetchall():
    print(f"  {r[0]:>6}: {r[1]:>6} rows  {r[2]}  ->  {r[3]}")

# Check for gaps in OHLCV (6H bars should be continuous)
print("\n=== OHLCV 6H gaps check (BTC) ===")
c.execute("""
    SELECT ts FROM ohlcv_1h 
    WHERE symbol='BTC' AND ts >= '2025-06-01' AND ts <= '2026-07-31'
    ORDER BY ts
""")
rows = c.fetchall()
print(f"  BTC 1H rows in range: {len(rows)}")

# Check 6H bar coverage
import pandas as pd
ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='BTC'", conn)
ohlcv['ts'] = pd.to_datetime(ohlcv['ts'])
ohlcv = ohlcv.sort_values('ts')
diffs = ohlcv['ts'].diff().dropna()
gaps = diffs[diffs > pd.Timedelta(hours=2)]
print(f"  BTC gaps > 2H: {len(gaps)}")
if len(gaps) > 0:
    print("  Top 10 gaps:")
    for idx in gaps.head(10).index:
        prev_ts = ohlcv.loc[ohlcv.index[ohlcv['ts'] < idx], 'ts'].iloc[-1]
        print(f"    {prev_ts} -> {idx}  ({diffs[idx]})")

# Check OI data
print("\n=== OI data check ===")
oi = pd.read_sql("SELECT * FROM open_interest WHERE symbol='BTC'", conn)
oi['ts'] = pd.to_datetime(oi['ts'])
oi = oi.sort_values('ts')
print(f"  BTC OI rows: {len(oi)}")
print(f"  Range: {oi['ts'].iloc[0]} -> {oi['ts'].iloc[-1]}")
oi_diffs = oi['ts'].diff().dropna()
oi_gaps = oi_diffs[oi_diffs > pd.Timedelta(hours=2)]
print(f"  BTC OI gaps > 2H: {len(oi_gaps)}")

# Check if data was recently updated
print("\n=== Recent data check ===")
c.execute("SELECT MAX(ts) FROM ohlcv_1h")
print(f"  Last OHLCV: {c.fetchone()[0]}")
c.execute("SELECT MAX(ts) FROM open_interest")
print(f"  Last OI: {c.fetchone()[0]}")

# Check for duplicate timestamps
c.execute("SELECT symbol, COUNT(*) FROM ohlcv_1h GROUP BY symbol, ts HAVING COUNT(*) > 1")
dups = c.fetchall()
print(f"\n  OHLCV duplicates: {len(dups)}")

conn.close()

# Compare with server DB hash
print("\n=== Server DB comparison ===")
import subprocess
result = subprocess.run(
    ['ssh', '-i', os.path.expanduser('~/.ssh/xnlh-new'), 'ubuntu@43.160.193.84',
     'md5sum /opt/xnlh/data/alpha_os.db'],
    capture_output=True, text=True, timeout=30
)
print(f"  Server MD5: {result.stdout.strip()}")
result2 = subprocess.run(['md5sum', DB], capture_output=True, text=True)
print(f"  Local  MD5: {result2.stdout.strip()}")
