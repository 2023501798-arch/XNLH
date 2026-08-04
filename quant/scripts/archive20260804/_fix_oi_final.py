#!/usr/bin/env python3
"""Delete all bad OI rows (oi=0) from 7/12 onwards, then re-fetch from 7/12."""
import sqlite3
import ccxt
import pandas as pd
import time

DB = '/opt/xnlh/data/alpha_os.db'
SYMBOLS = {
    'BTC': 'BTC/USDT:USDT',
    'HYPE': 'HYPE/USDT:USDT',
    'ZEC': 'ZEC/USDT:USDT',
}
# Bug actually started at 2026-07-12T05:00:00
FIX_START = '2026-07-12'

exchange = ccxt.binance({'options': {'defaultType': 'future'}})
conn = sqlite3.connect(DB)
c = conn.cursor()

for name, symbol in SYMBOLS.items():
    print(f"\n=== {name} ===")
    
    # Delete ALL rows from 7/12 onwards that have oi=0.00 (corrupted)
    c.execute("DELETE FROM open_interest WHERE symbol=? AND ts >= '2026-07-12T05' AND oi = 0.00", (name,))
    deleted = c.rowcount
    print(f"  Deleted {deleted} bad rows (oi=0.00 from 7/12T05+)")
    
    # Now re-fetch from 7/12 to fill the gap
    since_ms = int(pd.Timestamp('2026-07-12T05:00:00', tz='UTC').timestamp() * 1000)
    now_ms = int(pd.Timestamp.now(tz='UTC').timestamp() * 1000)
    
    all_records = []
    while since_ms < now_ms:
        try:
            data = exchange.fetch_open_interest_history(symbol, timeframe='1h', limit=500, since=since_ms)
            if not data:
                break
            for item in data:
                ts = pd.to_datetime(item['timestamp'], unit='ms').isoformat()
                oi = float(item.get('openInterestAmount', item.get('openInterest', 0)))
                oi_val = float(item.get('openInterestValue', item.get('openInterest', oi)))
                all_records.append((ts, name, oi, oi_val))
            since_ms = data[-1]['timestamp'] + 3600000
            if len(data) < 500:
                break
            time.sleep(0.3)
        except Exception as e:
            print(f"  Error: {e}")
            break
    
    print(f"  Fetched {len(all_records)} records from API")
    
    # Insert with REPLACE to overwrite any remaining bad data
    conn.executemany('INSERT OR REPLACE INTO open_interest VALUES (?,?,?,?)', all_records)
    conn.commit()
    
    # Verify continuity
    c.execute("""
        SELECT ts, oi, oi_value FROM open_interest 
        WHERE symbol=? AND ts >= '2026-07-12' AND ts <= '2026-07-14'
        ORDER BY ts LIMIT 10
    """, (name,))
    print(f"  First 10 rows after fix:")
    for r in c.fetchall():
        print(f"    {r[0]}  oi={r[1]:>18,.2f}  oi_value={r[2]:>20,.2f}")

# Final discontinuity check
print("\n=== FINAL DISCONTINUITY CHECK ===")
for sym in ['BTC', 'HYPE', 'ZEC']:
    c.execute("""
        SELECT ts, oi_value FROM open_interest 
        WHERE symbol=? AND ts >= '2026-07-01'
        ORDER BY ts
    """, (sym,))
    rows = c.fetchall()
    max_drop = 0
    max_drop_ts = ''
    for i in range(1, len(rows)):
        prev = rows[i-1][1]
        curr = rows[i][1]
        if prev > 0:
            drop = (prev - curr) / prev
            if drop > max_drop:
                max_drop = drop
                max_drop_ts = rows[i][0]
    print(f"  {sym}: max drop = {max_drop*100:.2f}% at {max_drop_ts}")

conn.close()
print("\nDONE")
