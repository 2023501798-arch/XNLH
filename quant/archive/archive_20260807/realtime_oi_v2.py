import ccxt
import json

ex = ccxt.binance({'options': {'defaultType': 'future'}})
syms = ['BTC/USDT:USDT', 'HYPE/USDT:USDT', 'ZEC/USDT:USDT']

print("Real-time OI from Binance Futures API")
print("=" * 70)

for s in syms:
    try:
        # Get ticker for price
        t = ex.fetch_ticker(s)
        price = t['last']
        
        # Get OI history (latest entry)
        oi_hist = ex.fetch_open_interest_history(s, timeframe='1h', limit=5)
        
        if oi_hist:
            latest = oi_hist[-1]
            oi_val = float(latest.get('openInterestValue', latest.get('openInterest', 0)))
            oi_raw = float(latest.get('openInterestAmount', latest.get('openInterest', 0)))
            
            ts = latest.get('timestamp', 0)
            from datetime import datetime, timezone
            dt = datetime.fromtimestamp(ts/1000, tz=timezone.utc) if ts else 'N/A'
            
            unit = 'B' if oi_val > 1e9 else 'M'
            div = 1e9 if oi_val > 1e9 else 1e6
            
            print(f"\n  {s}:")
            print(f"    Price:    {price:.2f}")
            print(f"    OI Value: {oi_val/div:.2f}{unit} (at {dt})")
            print(f"    OI Raw:   {oi_raw:.1f} coins")
            print(f"    24h Vol:  {t.get('quoteVolume', 0)/1e9:.2f}B USDT")
            
            # Show last 5 OI history
            print(f"    Last 5 OI entries:")
            for h in oi_hist:
                h_ts = h.get('timestamp', 0)
                h_dt = datetime.fromtimestamp(h_ts/1000, tz=timezone.utc) if h_ts else 'N/A'
                h_val = float(h.get('openInterestValue', h.get('openInterest', 0)))
                h_div = 1e9 if h_val > 1e9 else 1e6
                h_unit = 'B' if h_div == 1e9 else 'M'
                print(f"      {h_dt.strftime('%m-%d %H:%M')}  {h_val/h_div:.2f}{h_unit}")
        else:
            print(f"\n  {s}: No OI data returned")
    except Exception as e:
        print(f"\n  {s}: ERROR - {e}")

# Also check funding rates
print("\n\n" + "=" * 70)
print("Current Funding Rates")
print("=" * 70)
for s in syms:
    try:
        fr = ex.fetch_funding_rate(s)
        rate = fr.get('fundingRate', 0)
        print(f"  {s}: {rate*100:.4f}% (next: {fr.get('fundingDatetime', 'N/A')})")
    except Exception as e:
        print(f"  {s}: ERROR - {e}")
