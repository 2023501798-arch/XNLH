"""
Deep analysis: What actually determines factor effectiveness?
Not just OI level - also OI activity (chg rate), volatility, volume, funding.
Find the TRUE driver of factor alpha, not just a proxy.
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

conn2 = sqlite3.connect('/opt/xnlh/data/funding_binance.db')
funding = pd.read_sql("SELECT * FROM funding_rate", conn2)
conn2.close()

from trading.strategy_config import UNIVERSE as symbols

print("=" * 90)
print("DEEP ANALYSIS: What truly drives factor alpha?")
print("=" * 90)

all_data = {}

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
    
    d6 = df.resample('6h').agg({
        'open': 'first', 'high': 'max', 'low': 'min',
        'close': 'last', 'volume': 'sum'
    }).dropna()
    
    oi_col = 'oi_value' if 'oi_value' in io.columns else 'oi'
    o6 = io[oi_col].resample('6h').last().dropna()
    o6 = o6[o6 > 0]
    
    d6 = d6.join(o6.rename('oiv'), how='inner').dropna(subset=['oiv'])
    
    # Calculate multiple features
    d6['oi_chg'] = d6['oiv'].pct_change()  # the factor itself
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1  # 36h forward return
    
    # OI activity: rolling mean of |oi_chg| (how much OI is moving)
    d6['oi_activity_7d'] = d6['oi_chg'].abs().rolling(28).mean()  # 7-day avg activity
    d6['oi_activity_3d'] = d6['oi_chg'].abs().rolling(12).mean()  # 3-day avg activity
    
    # Volatility: rolling std of returns
    d6['ret'] = d6['close'].pct_change()
    d6['vol_7d'] = d6['ret'].rolling(28).std() * np.sqrt(4)  # 7-day annualized vol
    
    # Volume activity
    d6['vol_ratio'] = d6['volume'] / d6['volume'].rolling(28).mean()  # volume vs avg
    
    # OI level
    d6['oi_level'] = d6['oiv']
    
    # Rolling IC (28-bar window)
    window = 28
    ic_list = []
    for i in range(window, len(d6)):
        chunk = d6.iloc[i-window:i]
        valid = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(valid) >= 10:
            ic, p = stats.spearmanr(valid['oi_chg'], valid['fwd_ret'])
            ic_list.append({
                'ts': d6.index[i],
                'ic': ic,
                'p': p,
                'oi_level': d6['oiv'].iloc[i],
                'oi_activity_7d': d6['oi_activity_7d'].iloc[i] if not np.isnan(d6['oi_activity_7d'].iloc[i]) else np.nan,
                'oi_activity_3d': d6['oi_activity_3d'].iloc[i] if not np.isnan(d6['oi_activity_3d'].iloc[i]) else np.nan,
                'vol_7d': d6['vol_7d'].iloc[i] if not np.isnan(d6['vol_7d'].iloc[i]) else np.nan,
                'vol_ratio': d6['vol_ratio'].iloc[i] if not np.isnan(d6['vol_ratio'].iloc[i]) else np.nan,
                'ret': d6['ret'].iloc[i],
                'oi_chg': d6['oi_chg'].iloc[i],
            })
    
    ic_df = pd.DataFrame(ic_list).dropna(subset=['ic'])
    ic_df = ic_df.set_index('ts')
    
    all_data[sym] = ic_df
    
    oi_div = 1e9 if d6['oiv'].iloc[-1] > 1e9 else 1e6
    unit = 'B' if oi_div == 1e9 else 'M'
    
    # ===== Analysis 1: Correlation between each feature and IC =====
    print(f"\n  --- Feature vs IC correlation ---")
    print(f"  Which feature best predicts when factor works?")
    
    features = ['oi_level', 'oi_activity_7d', 'oi_activity_3d', 'vol_7d', 'vol_ratio']
    print(f"  {'Feature':<20} {'Corr w/ IC':>12} {'Corr w/ |IC|':>12} {'Corr p-val':>12}")
    print(f"  {'-'*58}")
    
    for feat in features:
        valid = ic_df.dropna(subset=[feat, 'ic'])
        if len(valid) < 20:
            print(f"  {feat:<20}  (insufficient data: {len(valid)})")
            continue
        
        corr_ic, p_ic = stats.spearmanr(valid[feat], valid['ic'])
        corr_abs, p_abs = stats.spearmanr(valid[feat], valid['ic'].abs())
        
        print(f"  {feat:<20} {corr_ic:>12.4f} {corr_abs:>12.4f} {p_ic:>12.4f}")
    
    # ===== Analysis 2: IC by OI activity buckets =====
    print(f"\n  --- IC by OI activity (7-day avg |oi_chg|) ---")
    act_pcts = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    act_thresholds = [np.nanpercentile(ic_df['oi_activity_7d'], p) for p in act_pcts]
    
    print(f"  {'Activity Range':>22} {'N':>5} {'MeanIC':>8} {'ICIR':>7} {'Sig%':>7} {'95%CI':>16}")
    print(f"  {'-'*68}")
    
    for i in range(len(act_thresholds)-1):
        lo, hi = act_thresholds[i], act_thresholds[i+1]
        mask = (ic_df['oi_activity_7d'] >= lo) & (ic_df['oi_activity_7d'] < hi)
        bucket = ic_df[mask]
        
        if len(bucket) < 10:
            continue
        
        n = len(bucket)
        mean_ic = bucket['ic'].mean()
        std_ic = bucket['ic'].std()
        icir = mean_ic / std_ic * np.sqrt(12) if std_ic > 0 else 0
        sig = (bucket['p'] < 0.1).mean() * 100
        ci_lo = mean_ic - 1.96 * std_ic / np.sqrt(n)
        ci_hi = mean_ic + 1.96 * std_ic / np.sqrt(n)
        
        print(f"  {lo*100:>9.3f}% - {hi*100:<9.3f}% {n:>5} {mean_ic:>8.4f} {icir:>7.3f} {sig:>6.1f}% {ci_lo:>7.4f},{ci_hi:>7.4f}")
    
    # ===== Analysis 3: IC by volatility buckets =====
    print(f"\n  --- IC by volatility (7-day annualized) ---")
    vol_pcts = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    vol_thresholds = [np.nanpercentile(ic_df['vol_7d'], p) for p in vol_pcts]
    
    print(f"  {'Vol Range':>22} {'N':>5} {'MeanIC':>8} {'ICIR':>7} {'Sig%':>7} {'95%CI':>16}")
    print(f"  {'-'*68}")
    
    for i in range(len(vol_thresholds)-1):
        lo, hi = vol_thresholds[i], vol_thresholds[i+1]
        mask = (ic_df['vol_7d'] >= lo) & (ic_df['vol_7d'] < hi)
        bucket = ic_df[mask]
        
        if len(bucket) < 10:
            continue
        
        n = len(bucket)
        mean_ic = bucket['ic'].mean()
        std_ic = bucket['ic'].std()
        icir = mean_ic / std_ic * np.sqrt(12) if std_ic > 0 else 0
        sig = (bucket['p'] < 0.1).mean() * 100
        ci_lo = mean_ic - 1.96 * std_ic / np.sqrt(n)
        ci_hi = mean_ic + 1.96 * std_ic / np.sqrt(n)
        
        print(f"  {lo*100:>9.1f}% - {hi*100:<9.1f}% {n:>5} {mean_ic:>8.4f} {icir:>7.3f} {sig:>6.1f}% {ci_lo:>7.4f},{ci_hi:>7.4f}")
    
    # ===== Analysis 4: IC by volume ratio =====
    print(f"\n  --- IC by volume ratio (current vs 7-day avg) ---")
    vr_pcts = [0, 20, 40, 60, 80, 100]
    vr_thresholds = [np.nanpercentile(ic_df['vol_ratio'], p) for p in vr_pcts]
    
    print(f"  {'VolRatio Range':>22} {'N':>5} {'MeanIC':>8} {'ICIR':>7} {'Sig%':>7}")
    print(f"  {'-'*52}")
    
    for i in range(len(vr_thresholds)-1):
        lo, hi = vr_thresholds[i], vr_thresholds[i+1]
        mask = (ic_df['vol_ratio'] >= lo) & (ic_df['vol_ratio'] < hi)
        bucket = ic_df[mask]
        
        if len(bucket) < 10:
            continue
        
        n = len(bucket)
        mean_ic = bucket['ic'].mean()
        std_ic = bucket['ic'].std()
        icir = mean_ic / std_ic * np.sqrt(12) if std_ic > 0 else 0
        sig = (bucket['p'] < 0.1).mean() * 100
        
        print(f"  {lo:>9.2f}x - {hi:<9.2f}x {n:>5} {mean_ic:>8.4f} {icir:>7.3f} {sig:>6.1f}%")
    
    # ===== Analysis 5: Combined - OI activity AND vol =====
    print(f"\n  --- IC by combined OI activity + volatility ---")
    
    act_median = np.nanmedian(ic_df['oi_activity_7d'])
    vol_median = np.nanmedian(ic_df['vol_7d'])
    
    combos = [
        ("High Act + High Vol", (ic_df['oi_activity_7d'] >= act_median) & (ic_df['vol_7d'] >= vol_median)),
        ("High Act + Low Vol",  (ic_df['oi_activity_7d'] >= act_median) & (ic_df['vol_7d'] < vol_median)),
        ("Low Act + High Vol",  (ic_df['oi_activity_7d'] < act_median) & (ic_df['vol_7d'] >= vol_median)),
        ("Low Act + Low Vol",   (ic_df['oi_activity_7d'] < act_median) & (ic_df['vol_7d'] < vol_median)),
    ]
    
    print(f"  {'Combo':>25} {'N':>5} {'MeanIC':>8} {'ICIR':>7} {'Sig%':>7} {'IC>0%':>7}")
    print(f"  {'-'*62}")
    
    for label, mask in combos:
        bucket = ic_df[mask]
        if len(bucket) < 10:
            print(f"  {label:>25}  (too few)")
            continue
        n = len(bucket)
        mean_ic = bucket['ic'].mean()
        std_ic = bucket['ic'].std()
        icir = mean_ic / std_ic * np.sqrt(12) if std_ic > 0 else 0
        sig = (bucket['p'] < 0.1).mean() * 100
        ic_pos = (bucket['ic'] > 0).mean() * 100
        print(f"  {label:>25} {n:>5} {mean_ic:>8.4f} {icir:>7.3f} {sig:>6.1f}% {ic_pos:>6.1f}%")
    
    # ===== Analysis 6: Current values =====
    print(f"\n  --- Current values ---")
    latest = ic_df.iloc[-1]
    print(f"    OI Level:          {latest['oi_level']/oi_div:.2f}{unit}")
    print(f"    OI Activity (7d):  {latest['oi_activity_7d']*100:.3f}%  (median: {act_median*100:.3f}%)")
    print(f"    OI Activity (3d):  {latest['oi_activity_3d']*100:.3f}%")
    print(f"    Volatility (7d):   {latest['vol_7d']*100:.1f}%  (median: {vol_median*100:.1f}%)")
    print(f"    Volume Ratio:      {latest['vol_ratio']:.2f}x  (median: {np.nanmedian(ic_df['vol_ratio']):.2f}x)")
    print(f"    Current IC:        {latest['ic']:.4f}  (p={latest['p']:.3f})")
    
    # Percentile of current activity
    act_pct = (ic_df['oi_activity_7d'] < latest['oi_activity_7d']).mean() * 100
    vol_pct = (ic_df['vol_7d'] < latest['vol_7d']).mean() * 100
    print(f"    Activity percentile: {act_pct:.0f}th")
    print(f"    Volatility percentile: {vol_pct:.0f}th")

# ===== CROSS-SYMBOL: Find universal trigger =====
print(f"\n\n{'='*90}")
print("CROSS-SYMBOL: Finding a UNIVERSAL trigger (not per-symbol OI level)")
print("=" * 90)

# Combine all symbols
combined = pd.concat([all_data[s] for s in symbols], keys=symbols, names=['symbol'])

print(f"\n  Total combined bars: {len(combined)}")

# What correlation does OI activity have with IC across ALL symbols?
valid = combined.dropna(subset=['oi_activity_7d', 'ic'])
corr, p = stats.spearmanr(valid['oi_activity_7d'], valid['ic'])
print(f"\n  OI Activity vs IC (all symbols combined):")
print(f"    Correlation: {corr:.4f} (p={p:.4e})")

valid2 = combined.dropna(subset=['vol_7d', 'ic'])
corr2, p2 = stats.spearmanr(valid2['vol_7d'], valid2['ic'])
print(f"\n  Volatility vs IC (all symbols combined):")
print(f"    Correlation: {corr2:.4f} (p={p2:.4e})")

valid3 = combined.dropna(subset=['oi_level', 'ic'])
corr3, p3 = stats.spearmanr(valid3['oi_level'], valid3['ic'])
print(f"\n  OI Level vs IC (all symbols combined):")
print(f"    Correlation: {corr3:.4f} (p={p3:.4e})")

# Universal activity thresholds
print(f"\n  --- Universal IC by OI activity percentile (all symbols) ---")
print(f"  {'Act Percentile':>18} {'N':>6} {'MeanIC':>8} {'ICIR':>7} {'Sig%':>7} {'IC>0%':>7}")
print(f"  {'-'*54}")

for lo_p, hi_p in [(0,20), (20,40), (40,60), (60,80), (80,100)]:
    lo_v = np.nanpercentile(combined['oi_activity_7d'], lo_p)
    hi_v = np.nanpercentile(combined['oi_activity_7d'], hi_p)
    bucket = combined[(combined['oi_activity_7d'] >= lo_v) & (combined['oi_activity_7d'] < hi_v)].dropna(subset=['ic'])
    
    if len(bucket) < 20:
        continue
    
    n = len(bucket)
    mean_ic = bucket['ic'].mean()
    std_ic = bucket['ic'].std()
    icir = mean_ic / std_ic * np.sqrt(12) if std_ic > 0 else 0
    sig = (bucket['p'] < 0.1).mean() * 100
    ic_pos = (bucket['ic'] > 0).mean() * 100
    
    print(f"  {lo_p:>7}th - {hi_p:<7}th {n:>6} {mean_ic:>8.4f} {icir:>7.3f} {sig:>6.1f}% {ic_pos:>6.1f}%")

# Find the activity threshold where IC becomes consistently positive
print(f"\n  --- Finding universal activity threshold ---")
for thresh_pct in [10, 20, 30, 40, 50, 60, 70, 80]:
    thresh = np.nanpercentile(combined['oi_activity_7d'], thresh_pct)
    above = combined[combined['oi_activity_7d'] >= thresh].dropna(subset=['ic'])
    below = combined[combined['oi_activity_7d'] < thresh].dropna(subset=['ic'])
    
    if len(above) < 10 or len(below) < 10:
        continue
    
    ic_above = above['ic'].mean()
    sig_above = (above['p'] < 0.1).mean() * 100
    ic_below = below['ic'].mean()
    sig_below = (below['p'] < 0.1).mean() * 100
    
    print(f"  P{thresh_pct:>2} ({thresh*100:>6.3f}%): above IC={ic_above:.4f} sig={sig_above:.0f}%  | below IC={ic_below:.4f} sig={sig_below:.0f}%")

# Current activity for each symbol
print(f"\n  --- Current OI activity for each symbol ---")
for sym in symbols:
    if sym in all_data:
        latest = all_data[sym].iloc[-1]
        act = latest['oi_activity_7d']
        pct = (combined['oi_activity_7d'] < act).mean() * 100
        print(f"    {sym}: activity={act*100:.3f}%  (P{pct:.0f} of all history)")
