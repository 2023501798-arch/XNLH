import sqlite3, pandas as pd, numpy as np
from datetime import datetime, timezone

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

# Reproduce exactly what alpha_engine does
lookback = 24
limit = (lookback + 48) * 6  # = 432

ohlcv = pd.read_sql('SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT ?', conn, params=('BTC', limit))
oi = pd.read_sql('SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT ?', conn, params=('BTC', limit))

print(f"OHLCV rows: {len(ohlcv)}, OI rows: {len(oi)}")
print(f"OHLCV ts dtype sample: {ohlcv['ts'].iloc[0]}")
print(f"OI ts dtype sample: {oi['ts'].iloc[0]}")

# Call build_signal (same as alpha_engine)
from trading.signal_builder import build_signal
d6 = build_signal('BTC', ohlcv, oi, lookback, 20)

if d6 is None:
    print("build_signal returned None")
    conn.close()
    exit()

print(f"\nd6 index tz: {d6.index.tz}")
print(f"d6 index[-1]: {d6.index[-1]} (type: {type(d6.index[-1])})")

now_utc = datetime.now(timezone.utc)
current_6h_start = now_utc.replace(hour=(now_utc.hour // 6) * 6, minute=0, second=0, microsecond=0)
print(f"now_utc: {now_utc} (type: {type(now_utc)})")
print(f"current_6h_start: {current_6h_start} (type: {type(current_6h_start)})")

# Test the comparison
try:
    result = d6.index[-1] >= current_6h_start
    print(f"\nd6.index[-1] >= current_6h_start: {result}")
except TypeError as e:
    print(f"\nTypeError in comparison: {e}")
    # Try without timezone
    current_6h_start_naive = current_6h_start.replace(tzinfo=None)
    result_naive = d6.index[-1] >= current_6h_start_naive
    print(f"Without tz: d6.index[-1] >= current_6h_start: {result_naive}")

# Show last 5 bars
print(f"\n=== Last 5 bars ===")
print(d6[['oiv','chg','pl','ph','signal']].tail(5).to_string())

# Apply the bar-dropping logic
if len(d6) >= 2 and d6.index[-1] >= current_6h_start:
    print(f"\nDropping forming bar at {d6.index[-1]}")
    d6 = d6.iloc[:-1]
else:
    print(f"\nNOT dropping last bar (comparison result: {d6.index[-1] >= current_6h_start})")

latest = d6.iloc[-1]
print(f"\nLatest bar used for signal: {d6.index[-1]}")
print(f"  chg: {latest['chg']:.6f}")
print(f"  signal: {int(latest['signal'])}")
print(f"  score (abs(chg)): {abs(latest['chg']):.6f}")

conn.close()
