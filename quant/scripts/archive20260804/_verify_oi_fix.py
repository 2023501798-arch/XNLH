#!/usr/bin/env python3
"""Verify OI data is now correct after fix."""
import sqlite3
conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
c = conn.cursor()

print("=== OI DATA VERIFICATION ===\n")

for sym in ['BTC', 'HYPE', 'ZEC']:
    print(f"--- {sym} ---")
    
    # Before fix (July 12 - last good data)
    c.execute("SELECT ts, oi, oi_value FROM open_interest WHERE symbol=? AND ts LIKE '2026-07-12%' ORDER BY ts LIMIT 1", (sym,))
    r = c.fetchone()
    print(f"  Jul 12 (before bug): oi={r[1]:,.2f}  oi_value={r[2]:,.2f}")
    
    # After fix (July 13 - was corrupted, now fixed)
    c.execute("SELECT ts, oi, oi_value FROM open_interest WHERE symbol=? AND ts LIKE '2026-07-13%' ORDER BY ts LIMIT 1", (sym,))
    r = c.fetchone()
    print(f"  Jul 13 (fixed):      oi={r[1]:,.2f}  oi_value={r[2]:,.2f}")
    
    # Latest
    c.execute("SELECT ts, oi, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT 1", (sym,))
    r = c.fetchone()
    print(f"  Latest:              oi={r[1]:,.2f}  oi_value={r[2]:,.2f}")
    
    # Check continuity (no 99% drops)
    c.execute("""
        SELECT ts, oi_value FROM open_interest 
        WHERE symbol=? AND ts >= '2026-07-10' 
        ORDER BY ts
    """, (sym,))
    rows = c.fetchall()
    max_drop = 0
    for i in range(1, len(rows)):
        prev = rows[i-1][1]
        curr = rows[i][1]
        if prev > 0:
            drop = (prev - curr) / prev
            if drop > max_drop:
                max_drop = drop
                max_drop_ts = rows[i][0]
    print(f"  Max drop: {max_drop*100:.2f}% at {max_drop_ts}")
    print()

conn.close()
