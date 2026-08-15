# -*- coding: utf-8 -*-
"""Check time alignment between backtest and live trading."""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3, pandas as pd, numpy as np
from trading.signal_builder import build_signal

DB_ALPHA = 'd:/XNLH/data/alpha_os.db'

conn = sqlite3.connect(DB_ALPHA)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

# Build signal for ETH to check 6H bar timestamps
for sym in ['ETH', 'HYPE', 'ZEC']:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        print(f"{sym}: No data!")
        continue
    
    # Check 6H bar timestamps
    print(f"\n{'='*70}")
    print(f"{sym} — 6H bar timestamps (first 10 + last 10)")
    print(f"{'='*70}")
    print(f"  Total 6H bars: {len(d6)}")
    print(f"  First 10 bars:")
    for ts in d6.index[:10]:
        print(f"    {ts}  (hour={ts.hour})")
    print(f"  Last 10 bars:")
    for ts in d6.index[-10:]:
        print(f"    {ts}  (hour={ts.hour})")
    
    # Check: are 6H bars aligned to 00/06/12/18 UTC?
    hours = d6.index.hour.unique()
    print(f"  Unique hours: {sorted(hours)}")
    
    # Check signal timestamps vs bar close timestamps
    # In live trading: signal is computed AFTER bar close, then executed at next bar open
    # In backtest: signal is on the bar, then entry is at next bar's open
    print(f"\n  Signal values at first 10 non-zero bars:")
    nonzero = d6[d6['signal'] != 0].head(10)
    for ts, row in nonzero.iterrows():
        print(f"    bar={ts}  signal={int(row['signal'])}  close={row['close']:.4f}  oiv={row['oiv']:.2f}  chg={row['chg']:.6f}")

# Now check the critical question: does the backtest engine read signal from bar[i-1] 
# and execute at bar[i].open? This means the signal is from the PREVIOUS closed bar.
print(f"\n{'='*70}")
print("CRITICAL: Backtest signal timing")
print(f"{'='*70}")
print("""
Backtest engine logic (portfolio_engine.py line 177 & 224):
  sig = int(data[sym]['signal'].iloc[row - 1])  # Read signal from PREVIOUS bar
  
  Entry: At bar[i], read signal from bar[i-1] (the last CLOSED bar)
         Execute at bar[i].open (with slippage)
         
  Exit:  At bar[i], read signal from bar[i-1]
         If signal == 0 or signal == -direction: exit at bar[i].open

This means:
  - Signal computed on bar[i-1] (which closed at bar[i-1].end)
  - Order placed at bar[i].open
  - There is NO look-ahead bias

Live trading logic (alpha_engine.py):
  - Every 6H: fetch latest CLOSED bar
  - Compute signal on that closed bar
  - Place order at current market price (≈ next bar open)

Timing should be aligned IF:
  1. 6H bars are at 00/06/12/18 UTC ✓
  2. Signal is read from previous closed bar ✓
  3. Execution is at next bar's open ✓
""")

# But let's verify: are the 6H bar timestamps the OPEN or CLOSE?
# resample('6h') with .agg(first/max/min/last) gives bars labeled at the START
# So bar labeled 2026-01-01 00:00 covers 00:00-06:00
# The "close" of this bar is the 05:00 1H candle
# The signal on this bar is computed using data up to 05:00
# In the backtest, this signal is read at bar 06:00 and executed at 06:00 open

# Check: what's the gap between signal bar and execution bar?
print("Verifying: signal bar vs execution bar timing")
d6_eth = build_signal('ETH', ohlcv_raw, oi_raw, lookback=24, threshold=20)
# Pick a trade signal
signal_bars = d6_eth[d6_eth['signal'] != 0]
if len(signal_bars) > 0:
    # First signal bar
    first_sig_ts = signal_bars.index[0]
    # The execution should happen at the NEXT 6H bar's open
    sig_idx = d6_eth.index.get_loc(first_sig_ts)
    if sig_idx + 1 < len(d6_eth):
        next_bar_ts = d6_eth.index[sig_idx + 1]
        print(f"  Signal bar:  {first_sig_ts}  (signal={int(d6_eth.iloc[sig_idx]['signal'])})")
        print(f"  Execute bar: {next_bar_ts}  (open={d6_eth.iloc[sig_idx+1]['open']:.4f})")
        print(f"  Gap: {next_bar_ts - first_sig_ts}")
        print(f"  Signal bar close: {d6_eth.iloc[sig_idx]['close']:.4f}")
        print(f"  Execute bar open: {d6_eth.iloc[sig_idx+1]['open']:.4f}")

# Now check the REAL issue: is the OI timestamp aligned with price?
print(f"\n{'='*70}")
print("OI vs Price timestamp alignment")
print(f"{'='*70}")

# The 6H bar at 00:00 covers 1H candles 00:00-05:00
# OI resampled with .last() picks the 05:00 OI value
# So the "close" of the 6H bar and the "last OI" should both be from 05:00
# This means they're aligned

# But wait - in live trading, the alpha_engine removes the unclosed bar:
# "Remove unclosed bar — same as alpha_engine._compute_signal"
# Let's check if the last bar in the data is the current unclosed bar

print(f"\n  ETH last 3 6H bars:")
for ts in d6_eth.index[-3:]:
    row = d6_eth.loc[ts]
    print(f"    {ts}  close={row['close']:.4f}  oiv={row['oiv']:.2f}  signal={int(row['signal'])}")

# Check if the 1H data's last bar is aligned
print(f"\n  ETH last 5 1H bars (raw):")
eth_raw = ohlcv_raw[ohlcv_raw['symbol'] == 'ETH'].tail(5)
for _, row in eth_raw.iterrows():
    print(f"    {row['ts']}  close={row['close']:.4f}")

print(f"\n  ETH last 5 OI bars (raw):")
eth_oi = oi_raw[oi_raw['symbol'] == 'ETH'].tail(5)
for _, row in eth_oi.iterrows():
    print(f"    {row['ts']}  oi={row['oi']:.2f}  oi_value={row['oi_value']:.2f}")
