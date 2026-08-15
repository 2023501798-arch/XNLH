#!/usr/bin/env python3
"""
Check raw data granularity in DB
1. Is it 1H native or resampled from 5min?
2. Are there gaps that would indicate 5min->1H resample issues?
3. Check actual bar timestamps to verify 1H spacing
"""
import sqlite3
import pandas as pd

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)

print("=== 1. BTC raw 1H bar timestamps in 2021-06 ===")
rows = conn.execute("""
    SELECT ts FROM ohlcv_1h 
    WHERE symbol='BTC' AND ts >= '2021-06-01T00:00:00' AND ts < '2021-06-02T00:00:00'
    ORDER BY ts
""").fetchall()
print(f"  Bars in one day (should be 24): {len(rows)}")
for r in rows:
    print(f"    {r[0]}")

print("\n=== 2. Check OI timestamps in 2021-06 ===")
rows2 = conn.execute("""
    SELECT ts FROM open_interest 
    WHERE symbol='BTC' AND ts >= '2021-06-01T00:00:00' AND ts < '2021-06-02T00:00:00'
    ORDER BY ts
""").fetchall()
print(f"  OI bars in one day (should be 24): {len(rows2)}")
for r in rows2:
    print(f"    {r[0]}")

print("\n=== 3. Check if OI is 5min data stored as 1H ===")
# If OI was 5min and resampled to 1H, each 1H bar should have consistent timestamps
# But if 5min OI was stored RAW (not resampled), we'd see 5min timestamps
rows3 = conn.execute("""
    SELECT ts FROM open_interest 
    WHERE symbol='BTC' AND ts >= '2021-06-01T00:00:00' AND ts < '2021-06-01T01:00:00'
    ORDER BY ts
""").fetchall()
print(f"  OI bars in first hour (if 1H: should be 1, if 5min: should be 12): {len(rows3)}")
for r in rows3:
    print(f"    {r[0]}")

print("\n=== 4. Check OI data source: metrics ZIP has 5min, what did we store? ===")
# The download_vision_oi_local.py downloaded 5min OI from metrics ZIP
# Did it store 5min or resample to 1H?
# Check: count rows per day for BTC OI
rows4 = conn.execute("""
    SELECT substr(ts, 1, 10) as day, COUNT(*) as n 
    FROM open_interest 
    WHERE symbol='BTC' AND ts >= '2021-06-01' AND ts < '2021-06-08'
    GROUP BY day ORDER BY day
""").fetchall()
print("  BTC OI rows per day (1H=24, 5min=288):")
for r in rows4:
    print(f"    {r[0]}: {r[1]} rows")

print("\n=== 5. Same for OHLCV ===")
rows5 = conn.execute("""
    SELECT substr(ts, 1, 10) as day, COUNT(*) as n 
    FROM ohlcv_1h 
    WHERE symbol='BTC' AND ts >= '2021-06-01' AND ts < '2021-06-08'
    GROUP BY day ORDER BY day
""").fetchall()
print("  BTC OHLCV rows per day (should be 24 for 1H):")
for r in rows5:
    print(f"    {r[0]}: {r[1]} rows")

print("\n=== 6. Check the download scripts to see what was actually done ===")

conn.close()
