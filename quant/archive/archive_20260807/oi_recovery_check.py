"""
Check if OI is recovering — look at recent daily/weekly OI levels and activity
"""
import sqlite3
import pandas as pd
import numpy as np

conn = sqlite3.connect('data/alpha_os.db')
oi = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

symbols = ['BTC', 'HYPE', 'ZEC']

print("=" * 80)
print("OI RECOVERY CHECK — Is OI coming back?")
print("=" * 80)

for sym in symbols:
    io = oi[oi['symbol'] == sym].copy()
    io['ts'] = pd.to_datetime(io['ts'], format='mixed', utc=True)
    io = io.set_index('ts').sort_index()
    if io.index.has_duplicates:
        io = io.sort_values('oi_value')
        io = io[~io.index.duplicated(keep='last')]
    
    o6 = io['oi_value'].resample('6h').last().dropna()
    o6 = o6[o6 > 0]
    
    # Daily OI
    daily = o6.resample('1D').last().dropna()
    daily.index = daily.index.tz_convert(None)
    
    # Recent daily levels
    recent = daily.loc['2026-07-01':]
    
    # OI change rate (activity)
    chg = o6.pct_change()
    daily_activity = chg.abs().resample('1D').mean()
    daily_activity.index = daily_activity.index.tz_convert(None)
    
    oi_div = 1e9 if daily.iloc[-1] > 1e9 else 1e6
    unit = 'B' if oi_div == 1e9 else 'M'
    
    print(f"\n{'='*70}")
    print(f"  {sym}")
    print(f"{'='*70}")
    
    # Peak vs current
    peak = daily.loc['2026-04-01':'2026-06-15'].max()
    trough = daily.loc['2026-06-01':'2026-07-15'].min()
    current = daily.iloc[-1]
    
    print(f"  Peak OI (May):    {peak/oi_div:.2f}{unit}")
    print(f"  Trough OI (Jun):  {trough/oi_div:.2f}{unit}")
    print(f"  Current OI:       {current/oi_div:.2f}{unit}")
    print(f"  Recovery from trough: {(current - trough) / trough * 100:+.1f}%")
    print(f"  vs Peak: {(current - peak) / peak * 100:+.1f}%")
    
    # Weekly trend
    weekly = daily.resample('1W').last()
    recent_weekly = weekly.loc['2026-06-15':]
    
    print(f"\n  Weekly OI Level:")
    print(f"  {'Week':<12} {'OI Level':>12} {'WoW Chg':>10}")
    print(f"  {'-'*36}")
    prev = None
    for w, val in recent_weekly.items():
        if prev is not None:
            chg_pct = (val - prev) / prev * 100
            print(f"  {w.strftime('%Y-%m-%d'):<12} {val/oi_div:>11.2f}{unit} {chg_pct:>+9.1f}%")
        else:
            print(f"  {w.strftime('%Y-%m-%d'):<12} {val/oi_div:>11.2f}{unit}")
        prev = val
    
    # Last 14 days daily
    print(f"\n  Last 14 days (daily):")
    print(f"  {'Date':<12} {'OI Level':>12} {'7D Chg%':>10} {'Activity':>10}")
    print(f"  {'-'*48}")
    last14 = daily.tail(14)
    act14 = daily_activity.tail(14)
    for d in last14.index:
        val = daily[d]
        idx = daily.index.get_loc(d)
        if idx >= 7:
            v7 = daily.iloc[idx - 7]
            chg7 = (val - v7) / v7 * 100
        else:
            chg7 = np.nan
        
        act_val = act14.get(d, np.nan)
        
        chg_str = f"{chg7:>+9.1f}%" if not np.isnan(chg7) else "       N/A"
        act_str = f"{act_val*100:>8.3f}%" if not np.isnan(act_val) else "      N/A"
        
        print(f"  {d.strftime('%Y-%m-%d'):<12} {val/oi_div:>11.2f}{unit} {chg_str} {act_str}")
    
    # 7-day rolling activity trend
    rolling_act = daily_activity.rolling(7).mean()
    recent_act = rolling_act.loc['2026-06-15':]
    
    print(f"\n  7-day rolling avg |OI change| (activity indicator):")
    print(f"  {'Date':<12} {'7D Avg Activity':>15}")
    print(f"  {'-'*30}")
    for d in recent_act.tail(14).index:
        val = recent_act[d]
        if not np.isnan(val):
            print(f"  {d.strftime('%Y-%m-%d'):<12} {val*100:>14.3f}%")
    
    # Compare recent 7 days vs previous 7 days vs peak
    recent7_act = daily_activity.tail(7).mean()
    prev7_act = daily_activity.iloc[-14:-7].mean()
    peak_act = daily_activity.loc['2026-04-01':'2026-05-31'].mean()
    
    print(f"\n  Activity comparison:")
    print(f"    Peak (Apr-May):     {peak_act*100:.3f}%")
    print(f"    Prev 7d (late Jul): {prev7_act*100:.3f}%")
    print(f"    Last 7d (now):      {recent7_act*100:.3f}%")
    print(f"    Trend: {'RECOVERING' if recent7_act > prev7_act else 'STILL DECLINING'} ({(recent7_act/prev7_act - 1)*100:+.1f}% vs prev 7d)")
    print(f"    vs Peak: {recent7_act/peak_act*100:.1f}%")

# Summary
print(f"\n\n{'='*80}")
print("OVERALL OI RECOVERY SUMMARY")
print("=" * 80)
print(f"\n{'Symbol':<8} {'Peak':>10} {'Trough':>10} {'Current':>10} {'Recov%':>8} {'Act Trend':>12}")
print("-" * 62)
for sym in symbols:
    io = oi[oi['symbol'] == sym].copy()
    io['ts'] = pd.to_datetime(io['ts'], format='mixed', utc=True)
    io = io.set_index('ts').sort_index()
    if io.index.has_duplicates:
        io = io.sort_values('oi_value')
        io = io[~io.index.duplicated(keep='last')]
    o6 = io['oi_value'].resample('6h').last().dropna()
    o6 = o6[o6 > 0]
    daily = o6.resample('1D').last().dropna()
    daily.index = daily.index.tz_convert(None)
    chg = o6.pct_change()
    daily_act = chg.abs().resample('1D').mean()
    
    peak = daily.loc['2026-04-01':'2026-06-15'].max()
    trough = daily.loc['2026-06-01':'2026-07-15'].min()
    current = daily.iloc[-1]
    
    recov = (current - trough) / trough * 100
    
    recent7 = daily_act.tail(7).mean()
    prev7 = daily_act.iloc[-14:-7].mean()
    trend = "UP" if recent7 > prev7 else "DOWN"
    
    oi_div = 1e9 if peak > 1e9 else 1e6
    unit = 'B' if oi_div == 1e9 else 'M'
    
    print(f"{sym:<8} {peak/oi_div:>9.1f}{unit} {trough/oi_div:>9.1f}{unit} {current/oi_div:>9.1f}{unit} {recov:>+7.1f}% {trend:>12}")
