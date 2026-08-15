import ccxt
import json

ex = ccxt.binance({'options': {'defaultType': 'future'}})
syms = ['BTC/USDT', 'HYPE/USDT', 'ZEC/USDT']

print("Real-time OI from Binance Futures API")
print("=" * 60)

for s in syms:
    try:
        t = ex.fetch_ticker(s)
        sym_ccxt = s.replace('/', '')
        oi_data = ex.fapiPublic_get_openinterest({'symbol': sym_ccxt})
        oi_raw = float(oi_data['openInterest'])
        price = t['last']
        oi_notional = oi_raw * price
        
        if oi_notional > 1e9:
            print(f"{s}: price={price:.2f}, OI_raw={oi_raw:.1f}, OI_notional={oi_notional/1e9:.2f}B")
        else:
            print(f"{s}: price={price:.2f}, OI_raw={oi_raw:.1f}, OI_notional={oi_notional/1e6:.1f}M")
    except Exception as e:
        print(f"{s}: ERROR {e}")

# Also get 24h volume for context
print("\n24h Volume:")
for s in syms:
    try:
        t = ex.fetch_ticker(s)
        vol = t.get('quoteVolume', 0)
        if vol > 1e9:
            print(f"  {s}: {vol/1e9:.2f}B USDT")
        else:
            print(f"  {s}: {vol/1e6:.1f}M USDT")
    except Exception as e:
        print(f"  {s}: ERROR {e}")
