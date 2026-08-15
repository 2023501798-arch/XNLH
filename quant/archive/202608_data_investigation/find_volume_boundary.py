#!/usr/bin/env python3
"""
Find the exact boundary where volume scale changes.
Vision daily klines: volume is in BTC (base asset)
CCXT live collection: volume might be in USDT (quote asset)
"""
import sqlite3

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)

print("=== Volume scale change detection ===")
print(f"  {'Timestamp':<22} {'Close':>12} {'Volume':>15} {'Vol/Close':>12}")
print("  " + "-" * 65)

# Sample every 4 hours from 2025-05-28 to 2025-06-04
rows = conn.execute("""
    SELECT ts, close, volume 
    FROM ohlcv_1h 
    WHERE symbol='BTC' 
    AND ts >= '2025-05-28T00:00:00' AND ts <= '2025-06-04T00:00:00'
    ORDER BY ts
""").fetchall()

for ts, close, vol in rows:
    ratio = vol / close if close > 0 else 0
    marker = ""
    if ratio > 10:
        marker = " <<< VOLUME JUMP"
    print(f"  {ts:<22} {close:>12,.2f} {vol:>15,.2f} {ratio:>12,.2f}{marker}")

# Also check HYPE around same period
print("\n=== HYPE volume around same period ===")
rows2 = conn.execute("""
    SELECT ts, close, volume 
    FROM ohlcv_1h 
    WHERE symbol='HYPE' 
    AND ts >= '2025-05-28T00:00:00' AND ts <= '2025-06-04T00:00:00'
    ORDER BY ts
""").fetchall()

for ts, close, vol in rows2[:10]:
    ratio = vol / close if close > 0 else 0
    print(f"  {ts:<22} {close:>12,.4f} {vol:>15,.2f} {ratio:>12,.2f}")

# Check what the live data fetcher stores
print("\n=== Check data fetcher code for volume unit ===")

conn.close()
