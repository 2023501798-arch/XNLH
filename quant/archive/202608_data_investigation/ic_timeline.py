"""
IC timeline: When exactly did IC start declining in 2026?
Show weekly IC for each symbol from April to August 2026.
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
from scipy.stats import spearmanr

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

from trading.strategy_config import UNIVERSE as symbols

print("=" * 100)
print("IC TIMELINE: When did IC start declining?")
print("=" * 100)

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
    
    # Weekly IC (Spearman, 28-bar rolling, sampled weekly)
    window = 28
    ic_list = []
    for i in range(window, len(d6) - 6):
        chunk = d6.iloc[i-window:i]
        valid = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(valid) >= 15:
            ic, p = spearmanr(valid['oi_chg'], valid['fwd_ret'])
            ic_list.append({
                'ts': d6.index[i],
                'ic': ic,
                'p': p,
                'activity': d6['oi_activity'].iloc[i],
            })
    
    ic_df = pd.DataFrame(ic_list).set_index('ts')
    
    # Sample weekly (every Monday)
    ic_weekly = ic_df.resample('W-MON').agg({
        'ic': 'mean',
        'p': 'mean',
        'activity': 'mean',
    })
    
    print(f"\n{'='*95}")
    print(f"  {sym} — Weekly IC (Spearman, 36h forward return)")
    print(f"{'='*95}")
    print(f"  {'Week':<12} {'IC':>8} {'p-value':>8} {'Sig?':>5} {'Activity':>10} {'Act P30?':>9}")
    print(f"  {'-'*58}")
    
    for ts, row in ic_weekly.iterrows():
        if ts < pd.Timestamp('2026-04-01', tz='UTC'):
            continue
        sig = "YES" if (row['p'] < 0.1 and row['ic'] > 0) else "no"
        act_pass = "PASS" if row['activity'] >= 0.01452 else "FAIL"
        
        # Mark transition
        marker = ""
        if ts >= pd.Timestamp('2026-05-01', tz='UTC') and ts <= pd.Timestamp('2026-06-15', tz='UTC'):
            if row['ic'] < 0.05:
                marker = " <-- IC开始走弱"
        
        print(f"  {ts.strftime('%Y-%m-%d'):<12} {row['ic']:>8.4f} {row['p']:>8.3f} {sig:>5} {row['activity']*100:>9.3f}% {act_pass:>9}{marker}")

# Cross-symbol summary
print(f"\n\n{'='*100}")
print("CROSS-SYMBOL SUMMARY: Key transition dates")
print("=" * 100)

# For each symbol, find when IC first dropped below 0.05 (sustained)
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
    
    d6 = df.resample('6h').agg({'close': 'last'}).dropna()
    o6 = io['oi_value'].resample('6h').last().dropna()
    o6 = o6[o6 > 0]
    d6 = d6.join(o6.rename('oiv'), how='inner')
    d6['oi_chg'] = d6['oiv'].pct_change()
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['oi_activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    window = 28
    ic_list = []
    for i in range(window, len(d6) - 6):
        chunk = d6.iloc[i-window:i]
        valid = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(valid) >= 15:
            ic, p = spearmanr(valid['oi_chg'], valid['fwd_ret'])
            ic_list.append({'ts': d6.index[i], 'ic': ic, 'activity': d6['oi_activity'].iloc[i]})
    
    ic_df = pd.DataFrame(ic_list).set_index('ts')
    ic_df['ic_smooth'] = ic_df['ic'].rolling(12).mean()
    
    # Find first sustained drop below 0.05 after April 2026
    post_apr = ic_df[ic_df.index >= pd.Timestamp('2026-04-01', tz='UTC')]
    low_mask = post_apr['ic_smooth'] < 0.05
    
    if low_mask.any():
        first_low = post_apr[low_mask].index[0]
        # What was the IC before this?
        before = post_apr[post_apr.index < first_low]
        if len(before) > 0:
            last_good_ic = before['ic_smooth'].iloc[-1]
            last_good_ts = before.index[-1]
        else:
            last_good_ic = 0
            last_good_ts = None
        
        activity_at_drop = post_apr.loc[first_low, 'activity']
        
        print(f"\n  {sym}:")
        print(f"    IC 最后一次健康: {last_good_ts.strftime('%Y-%m-%d') if last_good_ts else 'N/A'}  IC={last_good_ic:.4f}")
        print(f"    IC 首次跌破 0.05: {first_low.strftime('%Y-%m-%d')}  活跃度={activity_at_drop*100:.3f}%")
        
        # When did activity drop below P30?
        act_low = post_apr[post_apr['activity'] < 0.01452]
        if len(act_low) > 0:
            first_act_low = act_low.index[0]
            print(f"    活跃度首次跌破 P30: {first_act_low.strftime('%Y-%m-%d')}")
