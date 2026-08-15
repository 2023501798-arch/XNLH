#!/usr/bin/env python3
"""
BTC OI-Price relationship deep dive
- 2021 was a BULL market (BTC 29k -> 69k), so why was IC negative?
- Let's look at what actually happens when OI goes UP during a bull market
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3
import pandas as pd, numpy as np
from scipy.stats import spearmanr

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)

from trading.signal_builder import build_signal

ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

d6 = build_signal('BTC', ohlcv_raw, oi_raw, lookback=24, threshold=20)
d6 = d6.copy()
d6['oi_chg'] = d6['oiv'].pct_change(1)
d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
d6['year'] = d6.index.year

print("=" * 85)
print("  BTC: OI vs Price - what ACTUALLY happens?")
print("=" * 85)

# ============================================================
# 1. Price trend per year (was it bull or bear?)
# ============================================================
print("\n  1. BTC price trend per year (bull or bear?)")
for yr in sorted(d6['year'].unique()):
    yr_data = d6[d6['year'] == yr]
    start_price = yr_data['close'].iloc[0]
    end_price = yr_data['close'].iloc[-1]
    high = yr_data['high'].max()
    low = yr_data['low'].min()
    ret = (end_price / start_price - 1) * 100
    trend = "BULL" if ret > 20 else ("BEAR" if ret < -20 else "FLAT")
    print(f"    {yr}: ${start_price:,.0f} -> ${end_price:,.0f} ({ret:+.1f}%)  high=${high:,.0f} low=${low:,.0f}  [{trend}]")

# ============================================================
# 2. OI trend per year
# ============================================================
print("\n  2. OI trend per year")
for yr in sorted(d6['year'].unique()):
    yr_data = d6[d6['year'] == yr]
    start_oi = yr_data['oiv'].iloc[0]
    end_oi = yr_data['oiv'].iloc[-1]
    ret = (end_oi / start_oi - 1) * 100
    print(f"    {yr}: OI ${start_oi/1e9:.2f}B -> ${end_oi/1e9:.2f}B ({ret:+.1f}%)")

# ============================================================
# 3. The KEY question: during 2021 bull, when OI goes UP, 
#    does price go UP or DOWN in next 6H?
# ============================================================
print("\n  3. When OI goes UP, what happens to price 6H later?")
print(f"    {'Year':<6} {'OI+ bars':>8} {'avg_fwd_ret':>12} {'% positive':>11} {'avg OI chg':>12}")
print("    " + "-" * 55)
for yr in sorted(d6['year'].unique()):
    yr_data = d6[d6['year'] == yr]
    v = yr_data.dropna(subset=['oi_chg', 'fwd_ret'])
    oi_up = v[v['oi_chg'] > 0]
    if len(oi_up) < 5:
        continue
    avg_ret = oi_up['fwd_ret'].mean()
    pct_pos = (oi_up['fwd_ret'] > 0).mean() * 100
    avg_chg = oi_up['oi_chg'].mean()
    print(f"    {yr:<6} {len(oi_up):>8} {avg_ret:>+12.6f} {pct_pos:>10.1f}% {avg_chg:>+12.6f}")

# ============================================================
# 4. Same but for OI going DOWN
# ============================================================
print("\n  4. When OI goes DOWN, what happens to price 6H later?")
print(f"    {'Year':<6} {'OI- bars':>8} {'avg_fwd_ret':>12} {'% negative':>11} {'avg OI chg':>12}")
print("    " + "-" * 55)
for yr in sorted(d6['year'].unique()):
    yr_data = d6[d6['year'] == yr]
    v = yr_data.dropna(subset=['oi_chg', 'fwd_ret'])
    oi_down = v[v['oi_chg'] < 0]
    if len(oi_down) < 5:
        continue
    avg_ret = oi_down['fwd_ret'].mean()
    pct_neg = (oi_down['fwd_ret'] < 0).mean() * 100
    avg_chg = oi_down['oi_chg'].mean()
    print(f"    {yr:<6} {len(oi_down):>8} {avg_ret:>+12.6f} {pct_neg:>10.1f}% {avg_chg:>+12.6f}")

# ============================================================
# 5. Signal logic: LONG when chg >= ph (OI surges), SHORT when chg <= pl (OI drops)
#    In 2021 bull: OI surge -> price should go up -> LONG should work?
#    But IC is negative... let's check what the signal actually predicts
# ============================================================
print("\n  5. Signal breakdown: LONG signal performance per year")
print(f"    {'Year':<6} {'LONG n':>7} {'avg_fwd_ret':>12} {'win rate':>9} {'avg chg':>12} {'avg ph':>12}")
print("    " + "-" * 55)
for yr in sorted(d6['year'].unique()):
    yr_data = d6[d6['year'] == yr]
    longs = yr_data[(yr_data['signal'] == 1) & yr_data['fwd_ret'].notna()]
    if len(longs) < 5:
        continue
    avg_ret = longs['fwd_ret'].mean()
    wr = (longs['fwd_ret'] > 0).mean() * 100
    avg_chg = longs['chg'].mean()
    avg_ph = longs['ph'].mean()
    print(f"    {yr:<6} {len(longs):>7} {avg_ret:>+12.6f} {wr:>8.1f}% {avg_chg:>+12.6f} {avg_ph:>+12.6f}")

print("\n  6. Signal breakdown: SHORT signal performance per year")
print(f"    {'Year':<6} {'SHORT n':>7} {'avg_fwd_ret':>12} {'win rate':>9} {'avg chg':>12} {'avg pl':>12}")
print("    " + "-" * 55)
for yr in sorted(d6['year'].unique()):
    yr_data = d6[d6['year'] == yr]
    shorts = yr_data[(yr_data['signal'] == -1) & yr_data['fwd_ret'].notna()]
    if len(shorts) < 5:
        continue
    # For shorts, fwd_ret should be NEGATIVE to win
    avg_ret = longs['fwd_ret'].mean() if len(longs) > 0 else 0
    avg_ret_s = shorts['fwd_ret'].mean()
    wr = (shorts['fwd_ret'] < 0).mean() * 100
    avg_chg = shorts['chg'].mean()
    avg_pl = shorts['pl'].mean()
    print(f"    {yr:<6} {len(shorts):>7} {avg_ret_s:>+12.6f} {wr:>8.1f}% {avg_chg:>+12.6f} {avg_pl:>+12.6f}")

# ============================================================
# 7. The REAL question: is IC negative because of SHORT signals or LONG signals?
#    IC = corr(oi_chg, fwd_ret)
#    If IC is negative, it means: high OI chg -> low fwd_ret
#    Signal goes LONG when chg is high (above ph)
#    So negative IC means LONG signals are wrong
# ============================================================
print("\n  7. IC decomposition: is it LONG signals or SHORT signals that are wrong?")
print(f"    {'Year':<6} {'IC':>8} {'LONG avg_ret':>13} {'SHORT avg_ret':>14} {'LONG WR':>8} {'SHORT WR':>9}")
print("    " + "-" * 65)
for yr in sorted(d6['year'].unique()):
    yr_data = d6[d6['year'] == yr]
    v = yr_data.dropna(subset=['oi_chg', 'fwd_ret'])
    if len(v) < 10:
        continue
    ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
    
    longs = yr_data[(yr_data['signal'] == 1) & yr_data['fwd_ret'].notna()]
    shorts = yr_data[(yr_data['signal'] == -1) & yr_data['fwd_ret'].notna()]
    
    long_ret = longs['fwd_ret'].mean() if len(longs) > 0 else 0
    short_ret = shorts['fwd_ret'].mean() if len(shorts) > 0 else 0
    long_wr = (longs['fwd_ret'] > 0).mean() * 100 if len(longs) > 0 else 0
    short_wr = (shorts['fwd_ret'] < 0).mean() * 100 if len(shorts) > 0 else 0
    
    print(f"    {yr:<6} {ic:>+8.4f} {long_ret:>+13.6f} {short_ret:>+14.6f} {long_wr:>7.1f}% {short_wr:>8.1f}%")

# ============================================================
# 8. Extreme OI surges: what happens in top 5% OI increases?
# ============================================================
print("\n  8. Extreme OI surges (top 10% chg): what happens to price?")
print(f"    {'Year':<6} {'n':>5} {'avg_chg':>12} {'avg_fwd_ret':>12} {'win%':>7}")
print("    " + "-" * 45)
for yr in sorted(d6['year'].unique()):
    yr_data = d6[d6['year'] == yr]
    v = yr_data.dropna(subset=['oi_chg', 'fwd_ret'])
    if len(v) < 20:
        continue
    threshold = v['oi_chg'].quantile(0.90)
    extreme = v[v['oi_chg'] >= threshold]
    avg_ret = extreme['fwd_ret'].mean()
    wr = (extreme['fwd_ret'] > 0).mean() * 100
    print(f"    {yr:<6} {len(extreme):>5} {extreme['oi_chg'].mean():>+12.6f} {avg_ret:>+12.6f} {wr:>6.1f}%")

print(f"\n{'='*85}")
print("  DONE.")
