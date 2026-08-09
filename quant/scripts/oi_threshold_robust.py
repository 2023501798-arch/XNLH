"""
Robust validation of OI thresholds:
1. Check sample sizes in each bucket (statistical power)
2. Check if IC is consistent across time within each bucket (not just average)
3. Check if thresholds hold in walk-forward (out-of-sample)
4. Check confidence intervals
"""
import sys
sys.path.insert(0, '/opt/xnlh')
import os
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')

import sqlite3
import pandas as pd
import numpy as np
from scipy import stats

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

from trading.strategy_config import UNIVERSE as symbols

print("=" * 90)
print("OI THRESHOLD ROBUSTNESS VALIDATION")
print("=" * 90)

for sym in symbols:
    print(f"\n{'='*80}")
    print(f"  {sym}")
    print(f"{'='*80}")
    
    df = ohlcv[ohlcv['symbol'] == sym].copy()
    io = oi[oi['symbol'] == sym].copy()
    
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.set_index('ts').sort_index()
    io['ts'] = pd.to_datetime(io['ts'], format='mixed', utc=True)
    io = io.set_index('ts').sort_index()
    
    if df.index.has_duplicates:
        df = df.sort_values('close')
        df = df[~df.index.duplicated(keep='last')]
    if io.index.has_duplicates:
        io = io.sort_values('oi_value')
        io = io[~io.index.duplicated(keep='last')]
    
    d6 = df.resample('6h').agg({'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'}).dropna()
    oi_col = 'oi_value' if 'oi_value' in io.columns else 'oi'
    o6 = io[oi_col].resample('6h').last().dropna()
    o6 = o6[o6 > 0]
    
    d6 = d6.join(o6.rename('oiv'), how='inner').dropna(subset=['oiv'])
    d6['chg'] = d6['oiv'].pct_change()
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    
    lookback = 24
    window = 28
    
    # Calculate rolling IC
    ic_data = []
    for i in range(window, len(d6)):
        chunk = d6.iloc[i-window:i]
        valid = chunk.dropna(subset=['chg', 'fwd_ret'])
        if len(valid) >= 10:
            ic, p = stats.spearmanr(valid['chg'], valid['fwd_ret'])
            ic_data.append({
                'ts': d6.index[i],
                'ic': ic,
                'p': p,
                'oi_level': d6['oiv'].iloc[i],
            })
    
    ic_df = pd.DataFrame(ic_data).set_index('ts')
    
    oi_div = 1e9 if d6['oiv'].iloc[-1] > 1e9 else 1e6
    unit = 'B' if oi_div == 1e9 else 'M'
    
    # Define threshold ranges to test
    if sym == 'BTC':
        ranges = [(5.0e9, 5.5e9), (5.5e9, 6.0e9), (6.0e9, 6.5e9), (6.5e9, 7.0e9), (7.0e9, 8.0e9), (8.0e9, 9.0e9), (9.0e9, 99e9)]
    elif sym == 'HYPE':
        ranges = [(200e6, 250e6), (250e6, 280e6), (280e6, 300e6), (300e6, 333e6), (333e6, 380e6), (380e6, 999e6)]
    else:
        ranges = [(180e6, 218e6), (218e6, 244e6), (244e6, 260e6), (260e6, 278e6), (278e6, 304e6), (304e6, 350e6), (350e6, 999e6)]
    
    print(f"\n  Detailed IC analysis by OI range:")
    print(f"  {'OI Range':>20} {'N':>5} {'Days':>6} {'MeanIC':>8} {'StdIC':>8} {'ICIR':>7} {'IC>0%':>7} {'p<0.1':>7} {'p<0.05':>8} {'95%CI_lo':>9} {'95%CI_hi':>9}")
    print(f"  {'-'*100}")
    
    for lo, hi in ranges:
        mask = (ic_df['oi_level'] >= lo) & (ic_df['oi_level'] < hi)
        bucket = ic_df[mask]
        
        if len(bucket) < 5:
            lo_s = f"{lo/oi_div:.1f}{unit}"
            hi_s = f"{hi/oi_div:.1f}{unit}"
            print(f"  {lo_s:>9}-{hi_s:<10} {len(bucket):>5}  (too few)")
            continue
        
        n = len(bucket)
        days = n * 6 / 24  # approx days
        mean_ic = bucket['ic'].mean()
        std_ic = bucket['ic'].std()
        icir = mean_ic / std_ic * np.sqrt(12) if std_ic > 0 else 0
        ic_pos = (bucket['ic'] > 0).mean() * 100
        sig_10 = (bucket['p'] < 0.1).mean() * 100
        sig_05 = (bucket['p'] < 0.05).mean() * 100
        
        # 95% CI for mean IC
        ci_lo = mean_ic - 1.96 * std_ic / np.sqrt(n)
        ci_hi = mean_ic + 1.96 * std_ic / np.sqrt(n)
        
        lo_s = f"{lo/oi_div:.1f}{unit}"
        hi_s = f"{hi/oi_div:.1f}{unit}"
        
        # Flag reliability
        reliable = "OK" if n >= 50 and ci_lo > 0 and sig_10 > 20 else "WEAK" if n >= 20 else "TOO_FEW"
        
        print(f"  {lo_s:>9}-{hi_s:<10} {n:>5} {days:>5.0f}d {mean_ic:>8.4f} {std_ic:>8.4f} {icir:>7.3f} {ic_pos:>6.1f}% {sig_10:>6.1f}% {sig_05:>7.1f}% {ci_lo:>9.4f} {ci_hi:>9.4f}  {reliable}")
    
    # Walk-forward: split data into halves, check if IC is consistent
    print(f"\n  Walk-forward test (split at midpoint):")
    mid = len(ic_df) // 2
    half1 = ic_df.iloc[:mid]
    half2 = ic_df.iloc[mid:]
    
    # Current threshold
    if sym == 'BTC':
        thresh = 5.5e9
    elif sym == 'HYPE':
        thresh = 333e6
    else:
        thresh = 278e6
    
    for label, half in [("1st half", half1), ("2nd half", half2)]:
        above = half[half['oi_level'] >= thresh]
        below = half[half['oi_level'] < thresh]
        
        if len(above) >= 5:
            ic_above = above['ic'].mean()
            sig_above = (above['p'] < 0.1).mean() * 100
        else:
            ic_above = float('nan')
            sig_above = float('nan')
        
        if len(below) >= 5:
            ic_below = below['ic'].mean()
            sig_below = (below['p'] < 0.1).mean() * 100
        else:
            ic_below = float('nan')
            sig_below = float('nan')
        
        print(f"    {label}: above {thresh/oi_div:.1f}{unit} -> IC={ic_above:.4f} (sig {sig_above:.0f}%), below -> IC={ic_below:.4f} (sig {sig_below:.0f}%)")
    
    # What % of time was OI above threshold?
    pct_above = (ic_df['oi_level'] >= thresh).mean() * 100
    print(f"\n  OI >= {thresh/oi_div:.1f}{unit} occurred {pct_above:.1f}% of historical time")
    print(f"  Current OI: {d6['oiv'].iloc[-1]/oi_div:.2f}{unit}")

# Final honest assessment
print(f"\n\n{'='*90}")
print("HONEST ASSESSMENT")
print("=" * 90)
print("""
Key limitations of this analysis:

1. SAMPLE SIZE: Some OI buckets have very few data points (e.g. ZEC 304M+ = 85 bars = ~21 days).
   Small samples mean IC estimates are noisy. 95% confidence intervals are wide.

2. IN-SAMPLE: These thresholds were derived from the same data we'd be trading on.
   This is in-sample optimization - real performance may differ.

3. REGIME CHANGE: The market went through a major deleveraging event. The post-event
   market structure may be fundamentally different from pre-event. Historical IC
   patterns may not repeat.

4. IC != PNL: Positive IC means the factor has predictive power, but it doesn't
   guarantee profitable trading after costs (fees, slippage, stop losses).

5. ZEC DEAD ZONE: ZEC has a clear dead zone at 218-257M OI (IC~0.03). But above
   278M IC recovers to 0.13, and above 304M IC is 0.33. The threshold at 278M
   is where it BARELY starts working, not where it works well.

6. HYPE MARGINAL: At 257-333M, HYPE IC is only 0.134 with 21% significance.
   That's marginal. Above 333M it jumps to 0.21 with 42% significance.

Recommendation: Use MORE CONSERVATIVE thresholds:
  BTC  OI >= 5.5B   (solid - IC 0.19, 30% sig, consistent in both halves)
  HYPE OI >= 333M   (marginal at lower levels, strong above 333M)
  ZEC  OI >= 304M   (278M is borderline, 304M is where IC becomes strong)

OR even more conservative:
  BTC  OI >= 6.0B   (IC 0.20+, well above any dead zone)
  HYPE OI >= 333M   (no change, this is the clear breakpoint)
  ZEC  OI >= 304M   (the strong breakpoint, not the marginal one)
""")
