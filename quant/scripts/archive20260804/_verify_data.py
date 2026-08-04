import sqlite3, pandas as pd

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

# 1. Check BTC OI data around the bug period (July 12-13 transition)
print("=== BTC OI around CCXT field change (July 12-13) ===")
rows = conn.execute("""
    SELECT ts, oi, oi_value 
    FROM open_interest 
    WHERE symbol='BTC' AND ts >= '2026-07-12 20:00' AND ts <= '2026-07-13 10:00'
    ORDER BY ts
""").fetchall()
for r in rows:
    print(f"  {r[0]}  oi={r[1]:.2f}  oi_value={r[2]:.2f}")

# 2. Check current data sanity
print("\n=== Current BTC OI (latest 5) ===")
rows = conn.execute("""
    SELECT ts, oi, oi_value 
    FROM open_interest 
    WHERE symbol='BTC' ORDER BY ts DESC LIMIT 5
""").fetchall()
for r in rows:
    print(f"  {r[0]}  oi={r[1]:.2f}  oi_value={r[2]:.2f}")

# 3. Check if any oi_value=0 still exists in the DB
print("\n=== Count of oi_value=0 or negative (all symbols) ===")
rows = conn.execute("""
    SELECT symbol, COUNT(*) as cnt 
    FROM open_interest 
    WHERE oi_value <= 0 
    GROUP BY symbol
""").fetchall()
if rows:
    for r in rows:
        print(f"  {r[0]}: {r[1]} rows with oi_value <= 0")
else:
    print("  None found (clean)")

# 4. Check oi_value range for all symbols (should be in billions for BTC, etc.)
print("\n=== OI value range per symbol ===")
rows = conn.execute("""
    SELECT symbol, MIN(oi_value), MAX(oi_value), AVG(oi_value), COUNT(*)
    FROM open_interest
    WHERE ts >= '2026-07-13'
    GROUP BY symbol
""").fetchall()
for r in rows:
    print(f"  {r[0]}: min={r[1]:.2f}  max={r[2]:.2f}  avg={r[3]:.2f}  rows={r[4]}")

# 5. Check the repaired data specifically
print("\n=== BTC oi_value around repair timestamp (Aug 3) ===")
rows = conn.execute("""
    SELECT ts, oi, oi_value 
    FROM open_interest 
    WHERE symbol='BTC' AND ts >= '2026-08-02 20:00' AND ts <= '2026-08-03 12:00'
    ORDER BY ts
""").fetchall()
for r in rows:
    print(f"  {r[0]}  oi={r[1]:.2f}  oi_value={r[2]:.2f}")

# 6. Quick signal verification: compute chg for last 5 6H bars
print("\n=== Signal verification: BTC 6H OI chg (last 5 bars) ===")
df = pd.read_sql("SELECT ts, oi_value FROM open_interest WHERE symbol='BTC' ORDER BY ts", conn)
df['ts'] = pd.to_datetime(df['ts'])
df = df.set_index('ts').sort_index()
o6 = df['oi_value'].resample('6h').last().dropna()
o6 = o6[o6 > 0]
chg = o6.pct_change()
pl = chg.rolling(24).quantile(0.20)
ph = chg.rolling(24).quantile(0.80)
result = pd.DataFrame({'oi_value': o6, 'chg': chg, 'pl': pl, 'ph': ph})
print(result.tail(5).to_string())

conn.close()
