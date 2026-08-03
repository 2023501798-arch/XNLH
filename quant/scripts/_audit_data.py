import sqlite3, pandas as pd

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

print("=" * 60)
print("  DATA LAYER AUDIT")
print("=" * 60)

# 1. Data coverage per symbol
print("\n[1] Data Coverage")
for table in ['ohlcv_1h', 'open_interest', 'funding_rate']:
    print(f"\n  {table}:")
    rows = conn.execute(f"""
        SELECT symbol, COUNT(*), MIN(ts), MAX(ts)
        FROM {table} GROUP BY symbol ORDER BY symbol
    """).fetchall()
    for r in rows:
        print(f"    {r[0]}: {r[1]:>6} rows | {r[2][:10]} → {r[3][:10]}")

# 2. Data freshness (last record)
print("\n[2] Data Freshness (latest timestamps)")
for table in ['ohlcv_1h', 'open_interest']:
    rows = conn.execute(f"""
        SELECT symbol, MAX(ts) FROM {table} GROUP BY symbol ORDER BY symbol
    """).fetchall()
    for r in rows:
        print(f"  {table} {r[0]}: {r[1]}")

# 3. OI value sanity check
print("\n[3] OI Value Sanity (post 2026-07-12)")
rows = conn.execute("""
    SELECT symbol,
           MIN(oi_value), MAX(oi_value), AVG(oi_value),
           COUNT(CASE WHEN oi_value <= 0 THEN 1 END) as zeros,
           COUNT(*) as total
    FROM open_interest
    WHERE ts >= '2026-07-12'
    GROUP BY symbol ORDER BY symbol
""").fetchall()
for r in rows:
    ratio = r[4]/r[5]*100 if r[5] > 0 else 0
    print(f"  {r[0]}: min={r[1]:.0f}  max={r[2]:.0f}  avg={r[3]:.0f}  zeros={r[4]}/{r[5]} ({ratio:.1f}%)")

# 4. Check for gaps in 1H data (last 7 days)
print("\n[4] Data Gap Check (last 7 days, BTC)")
rows = conn.execute("""
    SELECT ts FROM ohlcv_1h
    WHERE symbol='BTC' AND ts >= '2026-07-27'
    ORDER BY ts
""").fetchall()
if len(rows) > 1:
    gaps = 0
    prev = pd.to_datetime(rows[0][0])
    for r in rows[1:]:
        curr = pd.to_datetime(r[0])
        diff = (curr - prev).total_seconds() / 3600
        if diff > 1.5:  # more than 1.5 hours = gap
            gaps += 1
            print(f"  GAP: {prev} → {curr} ({diff:.1f}h)")
        prev = curr
    if gaps == 0:
        print(f"  No gaps found ({len(rows)} consecutive hours)")

# 5. Check 6H bar coverage for signal calculation
print("\n[5] 6H Bar Coverage (lookback=24 needed)")
for sym in ['BTC', 'HYPE', 'ZEC']:
    rows = conn.execute(f"""
        SELECT COUNT(DISTINCT substr(ts, 1, 13))
        FROM open_interest WHERE symbol='{sym}' AND ts >= '2026-07-01'
    """).fetchone()
    print(f"  {sym}: {rows[0]} unique hours → ~{rows[0]//6} 6H bars")

# 6. Signal warmup status
print("\n[6] Signal Warmup Status")
now = pd.Timestamp.utcnow()
for sym in ['BTC', 'HYPE', 'ZEC']:
    rows = conn.execute(f"""
        SELECT MIN(ts) FROM open_interest WHERE symbol='{sym}'
    """).fetchone()
    first_ts = pd.to_datetime(rows[0])
    days = (now - first_ts).days
    bars_6h = days * 4
    print(f"  {sym}: first data {first_ts.strftime('%Y-%m-%d')} → {days} days → ~{bars_6h} 6H bars (need 24 for lookback)")

conn.close()
print("\n" + "=" * 60)
