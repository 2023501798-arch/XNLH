import sqlite3
conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

# Check when the oi_value <= 0 records occurred
print("=== BTC oi_value <= 0 records ===")
rows = conn.execute("""
    SELECT ts, oi, oi_value 
    FROM open_interest 
    WHERE symbol='BTC' AND oi_value <= 0
    ORDER BY ts
""").fetchall()
for r in rows:
    print(f"  {r[0]}  oi={r[1]}  oi_value={r[2]}")

print(f"\nTotal: {len(rows)} rows")

# Check ETH anomalous min
print("\n=== ETH oi_value anomalies (min=2.2M seems wrong) ===")
rows = conn.execute("""
    SELECT ts, oi, oi_value 
    FROM open_interest 
    WHERE symbol='ETH' AND oi_value < 100000000
    ORDER BY ts LIMIT 10
""").fetchall()
for r in rows:
    print(f"  {r[0]}  oi={r[1]}  oi_value={r[2]}")

# Check all symbols for any remaining token-amount in oi_value
print("\n=== Sanity: Any oi_value looking like token amount (very small)? ===")
rows = conn.execute("""
    SELECT symbol, ts, oi, oi_value 
    FROM open_interest 
    WHERE oi_value > 0 AND oi_value < 1000000
    AND ts >= '2026-07-13'
    ORDER BY ts LIMIT 20
""").fetchall()
for r in rows:
    print(f"  {r[0]}  {r[1]}  oi={r[2]}  oi_value={r[3]}")
if not rows:
    print("  None found (all clean)")

conn.close()
