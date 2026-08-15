"""
Find the OI level threshold: below what OI does the factor stop working?
Approach: 
1. Calculate rolling IC at each OI level
2. Find the OI threshold where IC becomes significant
3. Test different OI thresholds for backtest performance
"""
import sys
sys.path.insert(0, '/opt/xnlh')
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from scipy import stats

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

symbols = ['BTC', 'HYPE', 'ZEC']

print("=" * 90)
print("OI THRESHOLD ANALYSIS: Find the OI level where factor starts working")
print("=" * 90)

# For each symbol, calculate factor IC at different OI levels
all_results = {}

for sym in symbols:
    print(f"\n{'='*80}")
    print(f"  {sym}")
    print(f"{'='*80}")
    
    # Build 6H data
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
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1  # 36h forward return (6 bars)
    
    # Calculate factor: oiv_chg_6h (same as build_signal)
    lookback = 24
    d6['factor'] = d6['chg']
    
    # Rolling IC (168h window = 28 bars of 6h)
    window = 28
    ic_series = []
    for i in range(window, len(d6)):
        chunk = d6.iloc[i-window:i]
        valid = chunk.dropna(subset=['factor', 'fwd_ret'])
        if len(valid) >= 10:
            ic, p = stats.spearmanr(valid['factor'], valid['fwd_ret'])
            ic_series.append({
                'ts': d6.index[i],
                'ic': ic,
                'p': p,
                'oi_level': d6['oiv'].iloc[i],
                'oi_chg': d6['chg'].iloc[i],
            })
    
    ic_df = pd.DataFrame(ic_series)
    if ic_df.empty:
        print("  Not enough data")
        continue
    
    ic_df = ic_df.set_index('ts')
    
    # Analysis: IC performance at different OI levels
    oi_div = 1e9 if d6['oiv'].iloc[-1] > 1e9 else 1e6
    unit = 'B' if oi_div == 1e9 else 'M'
    
    print(f"\n  OI range: {d6['oiv'].min()/oi_div:.2f}{unit} - {d6['oiv'].max()/oi_div:.2f}{unit}")
    print(f"  Current OI: {d6['oiv'].iloc[-1]/oi_div:.2f}{unit}")
    
    # Split into OI buckets and calculate IC stats
    print(f"\n  IC by OI level bucket:")
    print(f"  {'OI Range':>25} {'N':>6} {'Mean IC':>10} {'IC>0 %':>8} {'Sig %':>8} {'Avg |IC|':>10}")
    print(f"  {'-'*70}")
    
    # Create buckets based on percentiles of OI
    oi_pcts = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    oi_thresholds = [np.percentile(ic_df['oi_level'], p) for p in oi_pcts]
    
    bucket_results = []
    for i in range(len(oi_thresholds)-1):
        lo, hi = oi_thresholds[i], oi_thresholds[i+1]
        mask = (ic_df['oi_level'] >= lo) & (ic_df['oi_level'] < hi)
        bucket = ic_df[mask]
        
        if len(bucket) < 5:
            continue
        
        mean_ic = bucket['ic'].mean()
        ic_pos = (bucket['ic'] > 0).mean() * 100
        sig_pct = (bucket['p'] < 0.1).mean() * 100
        avg_abs_ic = bucket['ic'].abs().mean()
        
        lo_str = f"{lo/oi_div:.1f}{unit}"
        hi_str = f"{hi/oi_div:.1f}{unit}"
        
        print(f"  {lo_str:>10} - {hi_str:<10} {len(bucket):>6} {mean_ic:>10.4f} {ic_pos:>7.1f}% {sig_pct:>7.1f}% {avg_abs_ic:>10.4f}")
        
        bucket_results.append({
            'oi_lo': lo, 'oi_hi': hi,
            'mean_ic': mean_ic, 'ic_pos': ic_pos,
            'sig_pct': sig_pct, 'avg_abs_ic': avg_abs_ic,
            'n': len(bucket)
        })
    
    # Now test specific OI thresholds: what if we only trade when OI > X?
    print(f"\n  Backtest simulation: Only trade when OI > threshold")
    print(f"  {'OI Threshold':>15} {'Bars':>6} {'Mean IC':>10} {'IC Std':>10} {'ICIR':>8} {'Sig %':>8} {'Win Rate':>10}")
    print(f"  {'-'*72}")
    
    # Test thresholds from 10th to 90th percentile
    test_pcts = [10, 20, 30, 40, 50, 60, 70, 80, 90]
    
    threshold_results = []
    for pct in test_pcts:
        threshold = np.percentile(ic_df['oi_level'], pct)
        
        above = ic_df[ic_df['oi_level'] >= threshold]
        below = ic_df[ic_df['oi_level'] < threshold]
        
        if len(above) < 10:
            continue
        
        mean_ic = above['ic'].mean()
        ic_std = above['ic'].std()
        icir = mean_ic / ic_std * np.sqrt(12) if ic_std > 0 else 0  # annualized approx
        sig_pct = (above['p'] < 0.1).mean() * 100
        
        # Simulate win rate: positive IC means factor predicts direction
        # Use factor sign to predict return sign
        valid_above = d6.loc[above.index].dropna(subset=['factor', 'fwd_ret'])
        if len(valid_above) > 0:
            # Long when factor in top quantile, short when in bottom
            ph = valid_above['factor'].rolling(lookback).quantile(0.80)
            pl = valid_above['factor'].rolling(lookback).quantile(0.20)
            signal = pd.Series(0, index=valid_above.index)
            signal[valid_above['factor'] >= ph] = 1
            signal[valid_above['factor'] <= pl] = -1
            
            # Win rate: signal direction matches return direction
            aligned = pd.DataFrame({'sig': signal, 'ret': valid_above['fwd_ret']}).dropna()
            if len(aligned[aligned['sig'] != 0]) > 0:
                wins = ((aligned['sig'] > 0) & (aligned['ret'] > 0)).sum() + \
                       ((aligned['sig'] < 0) & (aligned['ret'] < 0)).sum()
                total = (aligned['sig'] != 0).sum()
                wr = wins / total * 100 if total > 0 else 0
            else:
                wr = 0
        else:
            wr = 0
        
        th_str = f"{threshold/oi_div:.1f}{unit}"
        print(f"  {th_str:>15} {len(above):>6} {mean_ic:>10.4f} {ic_std:>10.4f} {icir:>8.3f} {sig_pct:>7.1f}% {wr:>9.1f}%")
        
        threshold_results.append({
            'threshold': threshold,
            'mean_ic': mean_ic,
            'icir': icir,
            'sig_pct': sig_pct,
            'win_rate': wr,
            'n': len(above)
        })
    
    # Also show what happens BELOW each threshold
    print(f"\n  Below threshold (factor OFF):")
    print(f"  {'OI Threshold':>15} {'Bars':>6} {'Mean IC':>10} {'ICIR':>8} {'Sig %':>8}")
    print(f"  {'-'*52}")
    for pct in test_pcts:
        threshold = np.percentile(ic_df['oi_level'], pct)
        below = ic_df[ic_df['oi_level'] < threshold]
        if len(below) < 5:
            continue
        mean_ic = below['ic'].mean()
        ic_std = below['ic'].std()
        icir = mean_ic / ic_std * np.sqrt(12) if ic_std > 0 else 0
        sig_pct = (below['p'] < 0.1).mean() * 100
        th_str = f"{threshold/oi_div:.1f}{unit}"
        print(f"  <{th_str:>14} {len(below):>6} {mean_ic:>10.4f} {icir:>8.3f} {sig_pct:>7.1f}%")
    
    # Find the sweet spot: lowest threshold where IC is still positive and significant
    print(f"\n  Finding sweet spot...")
    best_thresh = None
    best_score = -999
    for r in threshold_results:
        # Score: combination of IC significance and win rate
        score = r['mean_ic'] * r['sig_pct'] / 100 + r['win_rate'] / 100 - 0.5
        if score > best_score:
            best_score = score
            best_thresh = r
    
    if best_thresh:
        print(f"  Best threshold: {best_thresh['threshold']/oi_div:.2f}{unit}")
        print(f"    Mean IC: {best_thresh['mean_ic']:.4f}")
        print(f"    ICIR: {best_thresh['icir']:.3f}")
        print(f"    Sig %: {best_thresh['sig_pct']:.1f}%")
        print(f"    Win Rate: {best_thresh['win_rate']:.1f}%")
        print(f"    Bars above: {best_thresh['n']}")
        
        # Current status
        current_oi = d6['oiv'].iloc[-1]
        pct_below = (ic_df['oi_level'] < current_oi).mean() * 100
        print(f"\n  Current OI: {current_oi/oi_div:.2f}{unit} ({pct_below:.0f}th percentile)")
        print(f"  Gap to threshold: {(best_thresh['threshold'] - current_oi)/current_oi*100:+.1f}%")
    
    all_results[sym] = {
        'ic_df': ic_df,
        'threshold_results': threshold_results,
        'best_thresh': best_thresh,
        'current_oi': d6['oiv'].iloc[-1],
        'oi_div': oi_div,
        'unit': unit,
    }

# Final summary
print(f"\n\n{'='*90}")
print("FINAL SUMMARY: Recommended OI thresholds for reactivation")
print("=" * 90)
print(f"\n{'Symbol':<8} {'Current OI':>14} {'Threshold':>14} {'Gap':>10} {'IC above':>10} {'WR above':>10}")
print("-" * 68)

for sym, res in all_results.items():
    bt = res['best_thresh']
    if bt:
        cur = res['current_oi']
        div = res['oi_div']
        unit = res['unit']
        gap = (bt['threshold'] - cur) / cur * 100
        print(f"{sym:<8} {cur/div:>11.2f}{unit:>3} {bt['threshold']/div:>11.2f}{unit:>3} {gap:>+9.1f}% {bt['mean_ic']:>10.4f} {bt['win_rate']:>9.1f}%")

# What if we require ALL three above threshold simultaneously?
print(f"\n{'='*90}")
print("COMBINED TRIGGER: All three symbols must be above threshold")
print("=" * 90)

# Find periods when all 3 were above threshold
all_above = pd.DataFrame()
for sym, res in all_results.items():
    bt = res['best_thresh']
    if bt:
        s = res['ic_df']['oi_level'] >= bt['threshold']
        s.name = sym
        all_above = pd.concat([all_above, s], axis=1)

if not all_above.empty:
    all_above['all_true'] = all_above.all(axis=1)
    total_bars = len(all_above.dropna())
    all_true_bars = all_above['all_true'].sum()
    pct = all_true_bars / total_bars * 100 if total_bars > 0 else 0
    
    print(f"\n  Historical: {all_true_bars}/{total_bars} bars ({pct:.1f}%) had all 3 above threshold")
    
    # When was the last time all 3 were above?
    last_above = all_above[all_above['all_true']].index.max()
    if last_above is not pd.NaT:
        print(f"  Last time all 3 above: {last_above.strftime('%Y-%m-%d %H:%M UTC')}")
    
    # Current status
    current_status = []
    for sym in symbols:
        if sym in all_results:
            res = all_results[sym]
            bt = res['best_thresh']
            cur = res['current_oi']
            status = "ABOVE" if cur >= bt['threshold'] else "BELOW"
            gap = (bt['threshold'] - cur) / cur * 100
            current_status.append(f"    {sym}: {cur/res['oi_div']:.2f}{res['unit']} ({status}, {gap:+.1f}% to threshold)")
    
    print(f"\n  Current status:")
    for s in current_status:
        print(s)
    
    all_meet = all(all_results[s]['current_oi'] >= all_results[s]['best_thresh']['threshold'] for s in symbols if s in all_results)
    print(f"\n  ALL ABOVE: {'YES - Reactivate!' if all_meet else 'NO - Keep waiting'}")
