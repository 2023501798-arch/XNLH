#!/usr/bin/env python3
"""Check OI levels by month."""
import sqlite3
conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
c = conn.cursor()

for month_start, month_end, label in [
    ('2026-05-01', '2026-06-01', 'May 2026'),
    ('2026-06-01', '2026-07-01', 'June 2026'),
    ('2026-07-01', '2026-08-01', 'July 2026'),
    ('2026-08-01', '2026-09-01', 'August 2026'),
]:
    c.execute(f"SELECT symbol, AVG(oi_value), MIN(oi_value), MAX(oi_value) FROM open_interest WHERE ts >= '{month_start}' AND ts < '{month_end}' GROUP BY symbol")
    rows = c.fetchall()
    if not rows:
        continue
    print(f"\n=== {label} ===")
    for r in rows:
        print(f"  {r[0]:>6}: avg={r[1]:>15,.0f}  min={r[2]:>15,.0f}  max={r[3]:>15,.0f}")

# Also show weekly trend for recent months
print("\n=== WEEKLY OI TREND (BTC) ===")
c.execute("""
    SELECT 
        date(ts, 'weekday 0', '-6 days') as week,
        AVG(oi_value) as avg_oi
    FROM open_interest 
    WHERE symbol='BTC' AND ts >= '2026-06-01'
    GROUP BY week
    ORDER BY week
""")
for r in c.fetchall():
    print(f"  Week of {r[0]}: {r[1]:>15,.0f}")

print("\n=== WEEKLY OI TREND (HYPE) ===")
c.execute("""
    SELECT 
        date(ts, 'weekday 0', '-6 days') as week,
        AVG(oi_value) as avg_oi
    FROM open_interest 
    WHERE symbol='HYPE' AND ts >= '2026-06-01'
    GROUP BY week
    ORDER BY week
""")
for r in c.fetchall():
    print(f"  Week of {r[0]}: {r[1]:>15,.0f}")

print("\n=== WEEKLY OI TREND (ZEC) ===")
c.execute("""
    SELECT 
        date(ts, 'weekday 0', '-6 days') as week,
        AVG(oi_value) as avg_oi
    FROM open_interest 
    WHERE symbol='ZEC' AND ts >= '2026-06-01'
    GROUP BY week
    ORDER BY week
""")
for r in c.fetchall():
    print(f"  Week of {r[0]}: {r[1]:>15,.0f}")

conn.close()
