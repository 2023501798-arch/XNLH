#!/usr/bin/env python3
"""Check oi vs oi_value columns."""
import sqlite3
conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
c = conn.cursor()

print("=== BTC oi vs oi_value at different dates ===")
for date in ['2026-05-01', '2026-06-01', '2026-07-01', '2026-07-08', '2026-07-10', '2026-07-12', '2026-07-15', '2026-08-01', '2026-08-03']:
    c.execute("SELECT ts, oi, oi_value FROM open_interest WHERE symbol='BTC' AND ts LIKE ? ORDER BY ts LIMIT 1", (date + '%',))
    r = c.fetchone()
    if r:
        print(f"  {r[0]:>25}  oi={r[1]:>20,.2f}  oi_value={r[2]:>20,.2f}")
    else:
        print(f"  {date:>25}  NOT FOUND")

print("\n=== HYPE oi vs oi_value ===")
for date in ['2026-05-01', '2026-06-01', '2026-07-01', '2026-07-10', '2026-07-12', '2026-07-15', '2026-08-01', '2026-08-03']:
    c.execute("SELECT ts, oi, oi_value FROM open_interest WHERE symbol='HYPE' AND ts LIKE ? ORDER BY ts LIMIT 1", (date + '%',))
    r = c.fetchone()
    if r:
        print(f"  {r[0]:>25}  oi={r[1]:>20,.2f}  oi_value={r[2]:>20,.2f}")
    else:
        print(f"  {date:>25}  NOT FOUND")

print("\n=== ZEC oi vs oi_value ===")
for date in ['2026-05-01', '2026-06-01', '2026-07-01', '2026-07-10', '2026-07-15', '2026-08-01', '2026-08-03']:
    c.execute("SELECT ts, oi, oi_value FROM open_interest WHERE symbol='ZEC' AND ts LIKE ? ORDER BY ts LIMIT 1", (date + '%',))
    r = c.fetchone()
    if r:
        print(f"  {r[0]:>25}  oi={r[1]:>20,.2f}  oi_value={r[2]:>20,.2f}")
    else:
        print(f"  {date:>25}  NOT FOUND")

# Check when the change happened
print("\n=== BTC: When did oi_value change? (July 8-15, daily) ===")
c.execute("SELECT DATE(ts) as d, oi, oi_value FROM open_interest WHERE symbol='BTC' AND ts >= '2026-07-08' AND ts < '2026-07-16' GROUP BY d ORDER BY d")
for r in c.fetchall():
    print(f"  {r[0]}  oi={r[1]:>20,.2f}  oi_value={r[2]:>20,.2f}")

conn.close()
