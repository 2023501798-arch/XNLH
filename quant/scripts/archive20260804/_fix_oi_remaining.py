#!/usr/bin/env python3
"""Fix remaining bad OI rows and verify."""
import sqlite3
conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
c = conn.cursor()

# The old data before 7/13 stored oi_value in USDT (e.g. BTC=6.4B)
# After 7/13 bug, oi_value stored raw token amount (e.g. BTC=100K)
# We need to find rows where oi_value dropped >50% from previous row

for sym in ['BTC', 'HYPE', 'ZEC']:
    c.execute("""
        SELECT ts, oi, oi_value FROM open_interest 
        WHERE symbol=? AND ts >= '2026-07-12' AND ts <= '2026-07-14'
        ORDER BY ts
    """, (sym,))
    rows = c.fetchall()
    print(f"\n=== {sym} around 7/12-7/14 ===")
    for r in rows:
        print(f"  {r[0]}  oi={r[1]:>20,.2f}  oi_value={r[2]:>20,.2f}")

# Delete the remaining bad row at 7/13T00:00:00
print("\n=== Deleting bad rows ===")
for sym in ['BTC', 'HYPE', 'ZEC']:
    # Delete rows where oi=0 (these are the old-format rows that weren't overwritten)
    c.execute("""
        DELETE FROM open_interest 
        WHERE symbol=? AND ts >= '2026-07-13' AND oi = 0.00
    """, (sym,))
    deleted = c.rowcount
    print(f"  {sym}: deleted {deleted} rows with oi=0.00")

conn.commit()

# Verify no more discontinuities
print("\n=== POST-DELETE VERIFICATION ===")
for sym in ['BTC', 'HYPE', 'ZEC']:
    c.execute("""
        SELECT ts, oi, oi_value FROM open_interest 
        WHERE symbol=? AND ts >= '2026-07-12' AND ts <= '2026-07-14'
        ORDER BY ts LIMIT 5
    """, (sym,))
    print(f"\n  {sym}:")
    for r in c.fetchall():
        print(f"    {r[0]}  oi={r[1]:>20,.2f}  oi_value={r[2]:>20,.2f}")

# Check for any remaining huge drops
print("\n=== DISCONTINUITY CHECK ===")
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
            if drop > 0.3:  # >30% drop
                print(f"  {sym}: {drop*100:.1f}% drop at {rows[i][0]} ({prev:,.0f} -> {curr:,.0f})")
            if drop > max_drop:
                max_drop = drop
                max_drop_ts = rows[i][0]
    print(f"  {sym}: max drop = {max_drop*100:.2f}% at {max_drop_ts}")

conn.close()
