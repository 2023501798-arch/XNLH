#!/usr/bin/env python3
"""
Fix corrupted OI data in server DB.
7/13 onwards, oi_value stored raw token amount instead of USDT value.
Re-fetch from Binance API and overwrite.
"""
import sqlite3
import ccxt
import pandas as pd
import time
import sys

DB = '/opt/xnlh/data/alpha_os.db'
SYMBOLS = {
    'BTC': 'BTC/USDT:USDT',
    'HYPE': 'HYPE/USDT:USDT',
    'ZEC': 'ZEC/USDT:USDT',
}
# Fix from July 13 onwards
FIX_START = '2026-07-13'

exchange = ccxt.binance({'options': {'defaultType': 'future'}})
conn = sqlite3.connect(DB)
c = conn.cursor()

for name, symbol in SYMBOLS.items():
    print(f"\n=== Fixing {name} ({symbol}) ===")
    
    # Count corrupted rows
    c.execute(
        "SELECT COUNT(*) FROM open_interest WHERE symbol=? AND ts >= ?",
        (name, FIX_START)
    )
    count = c.fetchone()[0]
    print(f"  Corrupted rows (>= {FIX_START}): {count}")
    
    # Fetch historical OI data from Binance
    # Binance API allows max 500 per request, need to paginate
    all_records = []
    since = pd.Timestamp(FIX_START).value // 10**6  # ms
    
    # Fetch until now
    now_ms = pd.Timestamp.now(tz='UTC').value // 10**6
    
    while since < now_ms:
        try:
            data = exchange.fetch_open_interest_history(
                symbol, timeframe='1h', limit=500, since=since
            )
            if not data:
                break
            
            for item in data:
                ts = pd.to_datetime(item['timestamp'], unit='ms').isoformat()
                oi = float(item.get('openInterestAmount', item.get('openInterest', 0)))
                oi_val = float(item.get('openInterestValue',
                                        item.get('openInterest', oi)))
                all_records.append((ts, name, oi, oi_val))
            
            # Move since to last timestamp + 1h
            last_ts = data[-1]['timestamp']
            since = last_ts + 3600000  # +1h
            
            print(f"  Fetched {len(data)} rows, total so far: {len(all_records)}", end='\r')
            
            if len(data) < 500:
                break
            
            time.sleep(0.3)  # Rate limit
            
        except Exception as e:
            print(f"  Error: {e}")
            break
    
    print(f"  Total records to write: {len(all_records)}")
    
    if not all_records:
        print(f"  No data fetched, skipping")
        continue
    
    # Show sample before and after
    c.execute(
        "SELECT ts, oi, oi_value FROM open_interest WHERE symbol=? AND ts >= ? ORDER BY ts LIMIT 3",
        (name, FIX_START)
    )
    print(f"\n  BEFORE (first 3 rows):")
    for r in c.fetchall():
        print(f"    {r[0]}  oi={r[1]:,.2f}  oi_value={r[2]:,.2f}")
    
    # Overwrite with correct data
    conn.executemany(
        'INSERT OR REPLACE INTO open_interest VALUES (?,?,?,?)',
        all_records
    )
    conn.commit()
    
    # Show after
    c.execute(
        "SELECT ts, oi, oi_value FROM open_interest WHERE symbol=? AND ts >= ? ORDER BY ts LIMIT 3",
        (name, FIX_START)
    )
    print(f"\n  AFTER (first 3 rows):")
    for r in c.fetchall():
        print(f"    {r[0]}  oi={r[1]:,.2f}  oi_value={r[2]:,.2f}")
    
    # Show latest
    c.execute(
        "SELECT ts, oi, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT 1",
        (name,)
    )
    r = c.fetchone()
    print(f"\n  LATEST: {r[0]}  oi={r[1]:,.2f}  oi_value={r[2]:,.2f}")

conn.close()
print("\n\n=== DONE ===")
