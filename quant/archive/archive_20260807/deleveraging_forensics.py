"""
Deep dive into the deleveraging event: 
1. Find the exact trigger point (which asset crashed first?)
2. Measure the crash magnitude and speed
3. Check if it was a flash crash or gradual
4. Look for contagion pattern (which asset led, which followed)
5. Check liquidation proxy (funding rate spike + OI drop = forced liquidation)
"""
import sqlite3
import pandas as pd
import numpy as np

print("=" * 80)
print("DELEVERAGING EVENT FORENSIC ANALYSIS")
print("=" * 80)

conn = sqlite3.connect('data/alpha_os.db')
ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi = pd.read_sql("SELECT * FROM open_interest", conn)
funding = pd.read_sql("SELECT * FROM funding_rate", conn)
conn.close()

symbols = ['BTC', 'HYPE', 'ZEC']

# ============================================================
# 1. HOURLY PRICE ACTION during the crash (May 20 - June 10)
# ============================================================
print("\n[1] CRASH TIMELINE — Hourly Price Action (May 20 - June 10)")
print("-" * 80)

crash_data = {}
for sym in symbols:
    df = ohlcv[ohlcv['symbol'] == sym].copy()
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.set_index('ts').sort_index()
    if df.index.has_duplicates:
        df = df.sort_values('close')
        df = df[~df.index.duplicated(keep='last')]
    
    d6 = df.resample('6h').agg({'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'}).dropna()
    crash_data[sym] = d6

# Find the biggest 6H drops for each symbol
print("\nBiggest 6H price drops by symbol:")
for sym in symbols:
    d6 = crash_data[sym].copy()
    d6['ret_6h'] = d6['close'].pct_change() * 100
    d6 = d6.loc['2026-05-15':'2026-06-15']
    
    biggest = d6.nsmallest(8, 'ret_6h')[['close', 'ret_6h']]
    print(f"\n  {sym}:")
    print(f"  {'Time (UTC)':<22} {'Close':>12} {'6H Return':>12}")
    print(f"  {'-'*48}")
    for ts, row in biggest.iterrows():
        print(f"  {ts.strftime('%Y-%m-%d %H:%M'):<22} {row['close']:>12,.2f} {row['ret_6h']:>+11.1f}%")

# ============================================================
# 2. CONTAGION ANALYSIS — Which asset crashed first?
# ============================================================
print(f"\n\n[2] CONTAGION ANALYSIS — Which asset led the crash?")
print("-" * 80)

# Find the exact hour when each asset started dropping >5% in 6H
for sym in symbols:
    d6 = crash_data[sym].copy()
    d6['ret_6h'] = d6['close'].pct_change() * 100
    d6 = d6.loc['2026-05-25':'2026-06-15']
    
    # First 6H bar with >5% drop
    first_big_drop = d6[d6['ret_6h'] < -5]
    if len(first_big_drop) > 0:
        first_ts = first_big_drop.index[0]
        first_ret = first_big_drop.iloc[0]['ret_6h']
        print(f"  {sym}: First >5% drop at {first_ts.strftime('%Y-%m-%d %H:%M UTC')} ({first_ret:.1f}%)")
    else:
        print(f"  {sym}: No single 6H bar >5% drop found")

# ============================================================
# 3. OI EXODUS TIMELINE — When did money leave?
# ============================================================
print(f"\n\n[3] OI EXODUS TIMELINE — When did positions get closed?")
print("-" * 80)

for sym in symbols:
    io = oi[oi['symbol'] == sym].copy()
    io['ts'] = pd.to_datetime(io['ts'], format='mixed', utc=True)
    io = io.set_index('ts').sort_index()
    if io.index.has_duplicates:
        io = io.sort_values('oi_value')
        io = io[~io.index.duplicated(keep='last')]
    
    o6 = io['oi_value'].resample('6h').last().dropna()
    o6 = o6[o6 > 0]
    o6_ret = o6.pct_change() * 100
    
    # Find biggest OI drops
    biggest_oi_drops = o6_ret.nsmallest(10)
    print(f"\n  {sym} — Biggest 6H OI Drops:")
    print(f"  {'Time (UTC)':<22} {'OI Level':>15} {'OI 6H Chg':>12}")
    print(f"  {'-'*52}")
    for ts, ret in biggest_oi_drops.items():
        if ts.strftime('%Y-%m') in ['2026-05', '2026-06']:
            oi_val = o6.get(ts, np.nan)
            print(f"  {ts.strftime('%Y-%m-%d %H:%M'):<22} {oi_val:>15,.0f} {ret:>+11.1f}%")

# ============================================================
# 4. FUNDING RATE SPIKES — Proxy for liquidation cascades
# ============================================================
print(f"\n\n[4] FUNDING RATE ANALYSIS — Liquidation proxy")
print("-" * 80)

for sym in symbols:
    fr = funding[funding['symbol'] == sym].copy()
    if len(fr) == 0:
        continue
    fr['ts'] = pd.to_datetime(fr['ts'], format='mixed', utc=True)
    fr = fr.set_index('ts').sort_index()
    
    # Daily avg funding rate
    daily_fr = fr['rate'].resample('1D').mean() * 100
    daily_fr = daily_fr.loc['2026-05-01':]
    
    print(f"\n  {sym} — Daily Funding Rate (%):")
    print(f"  {'Date':<12} {'Funding%':>10} {'Flag':>15}")
    print(f"  {'-'*38}")
    for d, val in daily_fr.items():
        flag = ""
        if val < -0.01:
            flag = "*** LIQUIDATION"
        elif val < 0:
            flag = "* NEGATIVE"
        elif val > 0.008:
            flag = "* HIGH BULLISH"
        print(f"  {d.strftime('%Y-%m-%d'):<12} {val:>+9.4f}% {flag:>15}")

# ============================================================
# 5. INTER-ASSET CORRELATION — Did correlation spike during crash?
# ============================================================
print(f"\n\n[5] INTER-ASSET CORRELATION — Did the crash increase correlation?")
print("-" * 80)

# Compute rolling 7-day correlation between assets
daily_prices = {}
for sym in symbols:
    d6 = crash_data[sym]
    daily = d6['close'].resample('1D').last().dropna()
    daily_prices[sym] = daily

# Align
all_daily = pd.DataFrame(daily_prices).dropna()
all_daily_ret = all_daily.pct_change()

# Rolling 7-day correlation
for i, (a, b) in enumerate([('BTC', 'HYPE'), ('BTC', 'ZEC'), ('HYPE', 'ZEC')]):
    if a in all_daily_ret.columns and b in all_daily_ret.columns:
        rolling_corr = all_daily_ret[a].rolling(7).corr(all_daily_ret[b])
        recent = rolling_corr.loc['2026-04-01':]
        
        print(f"\n  {a} vs {b} — 7-day rolling correlation:")
        print(f"  {'Date':<12} {'Correlation':>12}")
        print(f"  {'-'*25}")
        for d, val in recent.items():
            if d.strftime('%Y-%m') in ['2026-05', '2026-06', '2026-07']:
                if not np.isnan(val):
                    print(f"  {d.strftime('%Y-%m-%d'):<12} {val:>+11.2f}")

# ============================================================
# 6. DRAWDOWN ANALYSIS — How deep and how fast?
# ============================================================
print(f"\n\n[6] DRAWDOWN ANALYSIS — Peak to trough")
print("-" * 80)

for sym in symbols:
    d6 = crash_data[sym]
    daily = d6['close'].resample('1D').last().dropna()
    
    # Find peak before crash
    peak_idx = daily.loc['2026-04-01':'2026-06-15'].idxmax()
    peak_val = daily[peak_idx]
    
    # Find trough after peak
    post_peak = daily.loc[peak_idx:'2026-07-15']
    trough_idx = post_peak.idxmin()
    trough_val = post_peak.min()
    
    # Recovery check
    post_trough = daily.loc[trough_idx:]
    current_val = daily.iloc[-1]
    
    dd_pct = (trough_val - peak_val) / peak_val * 100
    recovery_pct = (current_val - trough_val) / trough_val * 100
    
    print(f"\n  {sym}:")
    print(f"    Peak: {peak_idx.strftime('%Y-%m-%d')} @ {peak_val:,.2f}")
    print(f"    Trough: {trough_idx.strftime('%Y-%m-%d')} @ {trough_val:,.2f}")
    print(f"    Drawdown: {dd_pct:.1f}%")
    print(f"    Current: {current_val:,.2f} (recovery: {recovery_pct:+.1f}% from trough)")
    print(f"    Days peak to trough: {(trough_idx - peak_idx).days}")
    print(f"    Days trough to now: {(daily.index[-1] - trough_idx).days}")
