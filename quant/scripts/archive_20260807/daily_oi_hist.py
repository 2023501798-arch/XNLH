import ccxt
from datetime import datetime, timezone

ex = ccxt.binance({'options': {'defaultType': 'future'}})
syms = ['BTC/USDT:USDT', 'HYPE/USDT:USDT', 'ZEC/USDT:USDT']

print("Daily OI History (last 30 days) from Binance API")
print("=" * 80)

for s in syms:
    try:
        # Get daily OI history
        oi_hist = ex.fetch_open_interest_history(s, timeframe='1d', limit=30)
        
        print(f"\n{'='*70}")
        print(f"  {s}")
        print(f"{'='*70}")
        
        if not oi_hist:
            print("  No data")
            continue
        
        values = []
        for h in oi_hist:
            ts = h.get('timestamp', 0)
            dt = datetime.fromtimestamp(ts/1000, tz=timezone.utc) if ts else None
            oi_val = float(h.get('openInterestValue', h.get('openInterest', 0)))
            values.append(oi_val)
            
            div = 1e9 if oi_val > 1e9 else 1e6
            unit = 'B' if div == 1e9 else 'M'
            print(f"  {dt.strftime('%Y-%m-%d')}: {oi_val/div:.2f}{unit}")
        
        # Stats
        if values:
            peak_val = max(values)
            trough_val = min(values)
            current = values[-1]
            div = 1e9 if current > 1e9 else 1e6
            unit = 'B' if div == 1e9 else 'M'
            
            print(f"\n  Summary:")
            print(f"    30d Peak:    {peak_val/div:.2f}{unit}")
            print(f"    30d Trough:  {trough_val/div:.2f}{unit}")
            print(f"    Current:     {current/div:.2f}{unit}")
            print(f"    Recovery:    {(current-trough_val)/trough_val*100:+.1f}% from trough")
            print(f"    vs Peak:     {(current-peak_val)/peak_val*100:+.1f}%")
            
    except Exception as e:
        print(f"\n  {s}: ERROR - {e}")
        import traceback
        traceback.print_exc()

# Also check if there's been any significant change in the last 24h
print("\n\n" + "=" * 80)
print("Last 24h OI change (hourly data)")
print("=" * 80)
for s in syms:
    try:
        oi_hist = ex.fetch_open_interest_history(s, timeframe='1h', limit=24)
        if oi_hist and len(oi_hist) >= 2:
            first = float(oi_hist[0].get('openInterestValue', oi_hist[0].get('openInterest', 0)))
            last = float(oi_hist[-1].get('openInterestValue', oi_hist[-1].get('openInterest', 0)))
            chg = (last - first) / first * 100
            div = 1e9 if last > 1e9 else 1e6
            unit = 'B' if div == 1e9 else 'M'
            ts_last = oi_hist[-1].get('timestamp', 0)
            dt_last = datetime.fromtimestamp(ts_last/1000, tz=timezone.utc) if ts_last else 'N/A'
            
            print(f"  {s}: {first/div:.2f}{unit} -> {last/div:.2f}{unit} ({chg:+.2f}% in 24h, latest: {dt_last.strftime('%H:%M UTC')})")
    except Exception as e:
        print(f"  {s}: ERROR - {e}")
