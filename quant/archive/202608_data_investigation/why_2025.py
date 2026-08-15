#!/usr/bin/env python3
"""
Why did the OI factor become strong in 2025?
Check: OI volatility, trading volume, market regime shifts
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3
import pandas as pd, numpy as np
from scipy.stats import spearmanr

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)

print("=" * 85)
print("  WHY 2025? — OI Market Structure Analysis")
print("=" * 85)

for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    oh = pd.read_sql(f"SELECT ts, volume, close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", conn)
    oi = pd.read_sql(f"SELECT ts, oi_value FROM open_interest WHERE symbol='{sym}' ORDER BY ts", conn)
    
    if oh.empty or oi.empty:
        continue
    
    oh['ts'] = pd.to_datetime(oh['ts'], format='mixed', utc=True)
    oh = oh.set_index('ts').sort_index()
    oi['ts'] = pd.to_datetime(oi['ts'], format='mixed', utc=True)
    oi = oi.set_index('ts').sort_index()
    
    # Resample to 6H
    d6_oh = oh.resample('6h').agg({'volume':'sum', 'close':'last'}).dropna()
    o6 = oi['oi_value'].resample('6h').last().dropna()
    o6 = o6[o6 > 0]
    d6 = d6_oh.join(o6.rename('oiv'), how='inner').dropna(subset=['oiv'])
    
    d6['oi_chg'] = d6['oiv'].pct_change()
    d6['oi_chg_abs'] = d6['oi_chg'].abs()
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    
    # Rolling IC (28 bars = 7 days)
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0
    
    # Activity (28-bar mean abs oi change)
    d6['activity'] = d6['oi_chg_abs'].rolling(28).mean()
    
    # Yearly stats
    d6['year'] = d6.index.year
    
    print(f"\n{'='*85}")
    print(f"  {sym}")
    print(f"{'='*85}")
    print(f"  {'Year':<6} {'OI_Avg':>14} {'OI_Vol(CV)':>10} {'Activity':>10} {'IC_avg':>8} {'IC>0.1%':>8} {'Vol_avg':>12}")
    print("  " + "-" * 75)
    
    for yr in sorted(d6['year'].unique()):
        sub = d6[d6['year'] == yr]
        ic_sub = ic_7d[d6['year'] == yr]
        
        oi_avg = sub['oiv'].mean()
        oi_cv = sub['oiv'].std() / sub['oiv'].mean()  # coefficient of variation
        act_avg = sub['activity'].mean()
        ic_avg = ic_sub.mean()
        ic_pass = (ic_sub > 0.10).sum() / len(ic_sub) * 100 if len(ic_sub) > 0 else 0
        vol_avg = sub['volume'].mean()
        
        print(f"  {yr:<6} {oi_avg:>14,.0f} {oi_cv:>10.3f} {act_avg:>10.5f} {ic_avg:>8.3f} {ic_pass:>7.1f}% {vol_avg:>12,.0f}")
    
    # IC by year — is the factor predictive?
    print(f"\n  IC interpretation:")
    for yr in sorted(d6['year'].unique()):
        sub = d6[d6['year'] == yr]
        ic_sub = ic_7d[d6['year'] == yr].dropna()
        if len(ic_sub) > 0:
            med = ic_sub.median()
            pct_pos = (ic_sub > 0).mean() * 100
            print(f"    {yr}: IC median={med:.3f}, IC>0 in {pct_pos:.0f}% of bars")

conn.close()
print(f"\n{'='*85}")
print("  DONE.")
