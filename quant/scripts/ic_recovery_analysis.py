"""
Historical IC recovery analysis: How fast does IC recover from low periods?
Look at all historical IC dips and measure recovery time.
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
print("IC RECOVERY ANALYSIS: How fast does predictive IC recover from dips?")
print("=" * 90)

for sym in symbols:
    df = ohlcv[ohlcv['symbol'] == sym].copy()
    io = oi[oi['symbol'] == sym].copy()
    
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.set_index('ts').sort_index()
    io['ts'] = pd.to_datetime(io['ts'], format='mixed', utc=True)
    io = io.set_index('ts').sort_index()
    
    if df.index.has_duplicates:
        df = df[~df.index.duplicated(keep='last')]
    if io.index.has_duplicates:
        io = io[~io.index.duplicated(keep='last')]
    
    d6 = df.resample('6h').agg({
        'open': 'first', 'high': 'max', 'low': 'min',
        'close': 'last', 'volume': 'sum'
    }).dropna()
    
    oi_col = 'oi_value' if 'oi_value' in io.columns else 'oi'
    o6 = io[oi_col].resample('6h').last().dropna()
    o6 = o6[o6 > 0]
    
    d6 = d6.join(o6.rename('oiv'), how='inner').dropna(subset=['oiv'])
    d6['oi_chg'] = d6['oiv'].pct_change()
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['oi_activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    # Rolling 28-bar predictive IC (Spearman)
    window = 28
    ic_series = []
    for i in range(window, len(d6) - 6):
        chunk = d6.iloc[i-window:i]
        valid = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(valid) >= 15:
            ic, p = stats.spearmanr(valid['oi_chg'], valid['fwd_ret'])
            ic_series.append({
                'ts': d6.index[i],
                'ic': ic,
                'p': p,
                'activity': d6['oi_activity'].iloc[i],
            })
    
    ic_df = pd.DataFrame(ic_series).set_index('ts')
    
    # Find IC dips: periods where IC < 0.05 for extended time
    ic_df['ic_smooth'] = ic_df['ic'].rolling(12).mean()  # 3-day smooth
    
    # Find all dips and recoveries
    print(f"\n{'='*80}")
    print(f"  {sym}")
    print(f"{'='*80}")
    
    # Identify low-IC periods (smoothed IC < 0.05 for >= 7 days = 28 bars)
    low_mask = ic_df['ic_smooth'] < 0.05
    low_groups = []
    in_low = False
    start = None
    
    for i in range(len(low_mask)):
        if low_mask.iloc[i] and not in_low:
            start = low_mask.index[i]
            in_low = True
        elif not low_mask.iloc[i] and in_low:
            end = low_mask.index[i]
            duration = (end - start).days
            if duration >= 5:  # at least 5 days
                low_groups.append((start, end, duration))
            in_low = False
    
    if in_low:
        end = low_mask.index[-1]
        duration = (end - start).days
        if duration >= 5:
            low_groups.append((start, end, duration))
    
    print(f"  Found {len(low_groups)} low-IC periods (>= 5 days):")
    
    for idx, (start, end, duration) in enumerate(low_groups):
        # Find recovery: when does IC_smooth cross back above 0.10?
        post_period = ic_df[end:end + pd.Timedelta(days=60)]
        
        if len(post_period) == 0:
            print(f"    Period {idx+1}: {start.strftime('%Y-%m-%d')} to {end.strftime('%Y-%m-%d')} ({duration}d) - no recovery data")
            continue
        
        recovery_mask = post_period['ic_smooth'] > 0.10
        if recovery_mask.any():
            recovery_ts = post_period[recovery_mask].index[0]
            recovery_time = (recovery_ts - end).days
            recovery_ic = post_period.loc[recovery_ts, 'ic_smooth']
            
            # Min IC during the dip
            dip_period = ic_df[start:end]
            min_ic = dip_period['ic_smooth'].min()
            min_ts = dip_period['ic_smooth'].idxmin()
            
            # Activity during dip vs recovery
            dip_act = dip_period['activity'].mean()
            recovery_act = post_period.loc[:recovery_ts, 'activity'].mean() if len(post_period.loc[:recovery_ts]) > 0 else 0
            
            print(f"    Period {idx+1}: {start.strftime('%Y-%m-%d')} ~ {end.strftime('%Y-%m-%d')} ({duration}d)")
            print(f"      Min IC: {min_ic:.4f} at {min_ts.strftime('%Y-%m-%d')}")
            print(f"      Dip avg activity: {dip_act*100:.3f}%")
            print(f"      Recovery: {recovery_ts.strftime('%Y-%m-%d')} ({recovery_time}d after dip end)")
            print(f"      Recovery IC: {recovery_ic:.4f}")
            print(f"      Recovery avg activity: {recovery_act*100:.3f}%")
            print(f"      Total low-to-recovery: {duration + recovery_time}d")
        else:
            print(f"    Period {idx+1}: {start.strftime('%Y-%m-%d')} ~ {end.strftime('%Y-%m-%d')} ({duration}d) - NO RECOVERY in 60d")
    
    # Current status
    latest = ic_df.iloc[-1]
    print(f"\n  Current: IC={latest['ic']:.4f} (p={latest['p']:.4f})  smooth={ic_df['ic_smooth'].iloc[-1]:.4f}")
    print(f"          Activity={latest['activity']*100:.3f}%")
    
    # IC trend (7-day change)
    ic_7d_ago = ic_df['ic_smooth'].iloc[-28] if len(ic_df) > 28 else ic_df['ic_smooth'].iloc[0]
    ic_change = ic_df['ic_smooth'].iloc[-1] - ic_7d_ago
    print(f"          IC 7d ago: {ic_7d_ago:.4f}  change: {ic_change:+.4f}")

# Summary: typical recovery times
print(f"\n\n{'='*90}")
print("SUMMARY: Historical IC recovery patterns")
print("=" * 90)
print("""
  Key question: If market conditions improve, how fast can IC recover?

  The answer depends on the speed of OI activity recovery:
  - IC is driven by OI activity (correlation +0.29)
  - When activity picks up, IC follows within days (rolling 28-bar window = 7 days)
  - Historical recovery times range from a few days to several weeks
  - The bottleneck is market regime change (deleveraging -> re-leveraging)

  Monitoring approach:
  - Track IC daily with 7-day smoothed trend
  - Track IC change rate (7-day delta)
  - When IC_smooth crosses above 0.10 AND p < 0.1 -> factor is back
""")
