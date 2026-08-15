"""
Check latest OI data on server - including today Aug 7
"""
import sqlite3
import pandas as pd
import numpy as np

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
oi = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

symbols = ['BTC', 'HYPE', 'ZEC']

print("=" * 80)
print("SERVER OI CHECK - Latest data including today")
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
    
    daily = o6.resample('1D').last().dropna()
    daily.index = daily.index.tz_convert(None)
    
    oi_div = 1e9 if daily.iloc[-1] > 1e9 else 1e6
    unit = 'B' if oi_div == 1e9 else 'M'
    
    # Last 10 entries
    print(f"\n{'='*60}")
    print(f"  {sym} - Last 10 daily OI values")
    print(f"{'='*60}")
    for d, val in daily.tail(10).items():
        print(f"  {d.strftime('%Y-%m-%d')}  {val/oi_div:.2f}{unit}")
    
    # Last 5 raw 6h entries
    print(f"\n  Last 5 raw 6h entries:")
    for ts, val in o6.tail(5).items():
        ts_local = ts.tz_convert(None)
        print(f"  {ts_local.strftime('%Y-%m-%d %H:%M')}  {val/oi_div:.2f}{unit}")
    
    # Latest timestamp
    latest_ts = io.index.max()
    print(f"\n  Latest data point: {latest_ts.strftime('%Y-%m-%d %H:%M:%S UTC')}")
    
    # OI level comparison
    peak = daily.loc['2026-04-01':'2026-06-15'].max()
    trough = daily.loc['2026-06-01':'2026-07-15'].min()
    current = daily.iloc[-1]
    
    print(f"\n  Peak:    {peak/oi_div:.2f}{unit}")
    print(f"  Trough:  {trough/oi_div:.2f}{unit}")
    print(f"  Current: {current/oi_div:.2f}{unit}")
    print(f"  Recovery: {(current-trough)/trough*100:+.1f}% from trough")
    print(f"  vs Peak:  {(current-peak)/peak*100:+.1f}%")

# Also check 6h OI change rate (the actual factor input)
print(f"\n\n{'='*80}")
print("6H OI CHANGE RATE (factor input) - Last 7 days")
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
    chg6 = o6.pct_change()
    
    print(f"\n  {sym} - Last 10 6h OI changes:")
    print(f"  {'Time':<20} {'OI':>12} {'6h Chg%':>10}")
    print(f"  {'-'*44}")
    for ts, val in o6.tail(10).items():
        ts_local = ts.tz_convert(None)
        chg = chg6.get(ts, np.nan)
        oi_div = 1e9 if val > 1e9 else 1e6
        unit = 'B' if oi_div == 1e9 else 'M'
        chg_str = f"{chg*100:>+9.2f}%" if not np.isnan(chg) else "       N/A"
        print(f"  {ts_local.strftime('%Y-%m-%d %H:%M'):<20} {val/oi_div:>11.2f}{unit} {chg_str}")

# Weekly summary
print(f"\n\n{'='*80}")
print("WEEKLY OI TREND (recent 4 weeks)")
print("=" * 80)
print(f"\n{'Symbol':<8} {'2w ago':>12} {'1w ago':>12} {'Current':>12} {'Trend':>10}")
print("-" * 58)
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
    weekly = daily.resample('1W').last()
    
    w2 = weekly.iloc[-3] if len(weekly) >= 3 else np.nan
    w1 = weekly.iloc[-2] if len(weekly) >= 2 else np.nan
    w0 = weekly.iloc[-1]
    
    oi_div = 1e9 if w0 > 1e9 else 1e6
    unit = 'B' if oi_div == 1e9 else 'M'
    
    trend = "UP" if w0 > w1 else "DOWN"
    w0_str = f"{w0/oi_div:.1f}{unit}"
    w1_str = f"{w1/oi_div:.1f}{unit}" if not np.isnan(w1) else "N/A"
    w2_str = f"{w2/oi_div:.1f}{unit}" if not np.isnan(w2) else "N/A"
    
    print(f"{sym:<8} {w2_str:>12} {w1_str:>12} {w0_str:>12} {trend:>10}")
