import sqlite3, pandas as pd, numpy as np
from datetime import datetime, timezone

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

print("=" * 60)
print("  SIGNAL LOGIC VERIFICATION")
print("=" * 60)

# Reproduce what alpha_engine does for all 3 symbols
import sys
sys.path.insert(0, '/opt/xnlh')
from trading.signal_builder import build_signal

lookback = 24
threshold = 20
limit = (lookback + 48) * 6  # 432

now_utc = datetime.now(timezone.utc)
current_6h_start = now_utc.replace(hour=(now_utc.hour // 6) * 6, minute=0, second=0, microsecond=0)

print(f"\nCurrent UTC: {now_utc}")
print(f"Current 6H start: {current_6h_start}")
print(f"Lookback: {lookback} bars, Threshold: {threshold}%")

for sym in ['BTC', 'HYPE', 'ZEC']:
    ohlcv = pd.read_sql('SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT ?',
                        conn, params=(sym, limit))
    oi = pd.read_sql('SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT ?',
                     conn, params=(sym, limit))

    d6 = build_signal(sym, ohlcv, oi, lookback, threshold)
    if d6 is None or d6.empty:
        print(f"\n  {sym}: NO SIGNAL (insufficient data)")
        continue

    # Drop unclosed bar
    if d6.index.tz is None:
        d6.index = d6.index.tz_localize('UTC')
    if len(d6) >= 2 and d6.index[-1] >= current_6h_start:
        d6 = d6.iloc[:-1]

    latest = d6.iloc[-1]
    sig_val = int(latest['signal'])
    direction = 'LONG' if sig_val == 1 else 'SHORT' if sig_val == -1 else 'FLAT'

    print(f"\n  {sym}:")
    print(f"    Latest closed bar: {d6.index[-1]}")
    print(f"    OI Value: {latest['oiv']:.0f}")
    print(f"    OI Chg: {latest['chg']*100:.4f}%")
    print(f"    PL (20th): {latest['pl']*100:.4f}%")
    print(f"    PH (80th): {latest['ph']*100:.4f}%")
    print(f"    Signal: {direction} (score={abs(latest['chg']):.6f})")
    print(f"    chg <= pl? {latest['chg'] <= latest['pl']}")
    print(f"    chg >= ph? {latest['chg'] >= latest['ph']}")
    print(f"    Degenerate? {latest['pl'] == latest['ph']}")

    # Show last 3 signals
    print(f"    Last 3 bars signals:")
    for i in range(-3, 0):
        if abs(i) <= len(d6):
            row = d6.iloc[i]
            s = 'LONG' if int(row['signal']) == 1 else 'SHORT' if int(row['signal']) == -1 else 'FLAT'
            print(f"      {d6.index[i]}: chg={row['chg']*100:+.4f}%  pl={row['pl']*100:.4f}%  ph={row['ph']*100:.4f}%  → {s}")

# Check ETH anomaly
print("\n\n[ETH OI Anomaly Check]")
rows = conn.execute("""
    SELECT ts, oi, oi_value FROM open_interest
    WHERE symbol='ETH' AND oi_value < 10000000
    ORDER BY ts DESC LIMIT 5
""").fetchall()
for r in rows:
    print(f"  {r[0]}  oi={r[1]}  oi_value={r[2]}")
if not rows:
    print("  No anomalies found")

# Check ZEC anomaly
print("\n[ZEC OI Anomaly Check]")
rows = conn.execute("""
    SELECT ts, oi, oi_value FROM open_interest
    WHERE symbol='ZEC' AND oi_value < 10000000
    ORDER BY ts DESC LIMIT 5
""").fetchall()
for r in rows:
    print(f"  {r[0]}  oi={r[1]}  oi_value={r[2]}")
if not rows:
    print("  No anomalies found")

conn.close()
