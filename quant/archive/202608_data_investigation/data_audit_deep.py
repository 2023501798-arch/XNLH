#!/usr/bin/env python3
"""Deep dive on specific issues found in audit."""
import sqlite3
import pandas as pd

DB = '/opt/xnlh/data/alpha_os.db'
conn = sqlite3.connect(DB)

print("=" * 74)
print("  DEEP DIVE: Key Issues")
print("=" * 74)

# ============================================================
# Issue 1: BTC volume — 2021-2024 is futures? or something else?
# ============================================================
print("\n=== 1. BTC Volume transition ===")
df = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='BTC' AND ts >= '2025-05-15' AND ts < '2025-06-15' ORDER BY ts", conn)
df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
print(f"  BTC 2025-05-15 ~ 06-15 (around transition):")
for _, r in df.iloc[::24].iterrows():  # daily sample
    print(f"    {r['ts'].strftime('%Y-%m-%d')} O={r['open']:.0f} C={r['close']:.0f} V={r['volume']:,.0f}")

# ============================================================
# Issue 2: ZEC 5145h gap — where is it?
# ============================================================
print("\n=== 2. ZEC 5145h gap ===")
df = pd.read_sql("SELECT ts FROM ohlcv_1h WHERE symbol='ZEC' ORDER BY ts", conn)
df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
df = df.sort_values('ts')
diffs = df['ts'].diff().dropna()
big_gap = diffs[diffs > pd.Timedelta(hours=2)]
if len(big_gap) > 0:
    for idx in big_gap.index:
        gap_start = df['ts'].iloc[idx-1]
        gap_end = df['ts'].iloc[idx]
        gap_h = (gap_end - gap_start).total_seconds() / 3600
        print(f"  Gap: {gap_start} → {gap_end} ({gap_h:.0f}h = {gap_h/24:.0f} days)")

# ============================================================
# Issue 3: ZEC 918% price jump at 2026-01-01 08:00
# ============================================================
print("\n=== 3. ZEC 918% price jump ===")
df = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='ZEC' AND ts >= '2025-12-31' AND ts < '2026-01-03' ORDER BY ts", conn)
df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
print(f"  ZEC around 2026-01-01:")
for _, r in df.iterrows():
    print(f"    {r['ts'].strftime('%Y-%m-%d %H:%M')} O={r['open']:.2f} C={r['close']:.2f} V={r['volume']:,.0f}")

# ============================================================
# Issue 4: ETH OI 190223% jump at 2026-07-30
# ============================================================
print("\n=== 4. ETH OI 190223% jump ===")
df = pd.read_sql("SELECT ts, oi_value FROM open_interest WHERE symbol='ETH' AND ts >= '2026-07-29' AND ts < '2026-08-01' ORDER BY ts", conn)
df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
print(f"  ETH OI around 2026-07-30:")
for _, r in df.iterrows():
    print(f"    {r['ts'].strftime('%Y-%m-%d %H:%M')} OI={r['oi_value']:,.0f}")

# ============================================================
# Issue 5: BTC 564 missing rows — where?
# ============================================================
print("\n=== 5. BTC 564h gap ===")
df = pd.read_sql("SELECT ts FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts", conn)
df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
df = df.sort_values('ts')
diffs = df['ts'].diff().dropna()
big_gap = diffs[diffs > pd.Timedelta(hours=2)]
if len(big_gap) > 0:
    for idx in big_gap.index:
        gap_start = df['ts'].iloc[idx-1]
        gap_end = df['ts'].iloc[idx]
        gap_h = (gap_end - gap_start).total_seconds() / 3600
        print(f"  Gap: {gap_start} → {gap_end} ({gap_h:.0f}h = {gap_h/24:.0f} days)")

# ============================================================
# Issue 6: volume <= 0 rows
# ============================================================
print("\n=== 6. Volume <= 0 ===")
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    rows = conn.execute(f"SELECT ts, volume FROM ohlcv_1h WHERE symbol='{sym}' AND volume <= 0").fetchall()
    if rows:
        for r in rows:
            print(f"  {sym}: ts={r[0]} volume={r[1]}")

# ============================================================
# Issue 7: Check if 2021-2025 BTC/ETH/ZEC data is really futures
# Compare known futures prices vs what we have
# ============================================================
print("\n=== 7. Futures verification — known prices ===")
# ETH 2024-01-01 00:00 UTC futures was around 2281
# Let's check if our data matches
for sym in ['BTC', 'ETH', 'ZEC']:
    r = conn.execute(f"SELECT ts, open, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '2024-01-01' AND ts < '2024-01-01 02:00'").fetchall()
    print(f"  {sym} 2024-01-01:")
    for row in r:
        print(f"    {row[0]} O={row[1]:.2f} C={row[2]:.2f} V={row[3]:.0f}")
    
    # Compare with 2025-06-01 (known futures)
    r = conn.execute(f"SELECT ts, open, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '2025-06-01' AND ts < '2025-06-01 02:00'").fetchall()
    print(f"  {sym} 2025-06-01:")
    for row in r:
        print(f"    {row[0]} O={row[1]:.2f} C={row[2]:.2f} V={row[3]:.0f}")

conn.close()
print("\nDONE.")
