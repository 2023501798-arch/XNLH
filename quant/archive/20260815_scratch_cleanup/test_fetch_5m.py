import sys, sqlite3, time, requests
from datetime import datetime, timezone
import ccxt

PROXY = 'http://127.0.0.1:10808'

print("Testing direct and proxy connection to Binance...")
# Try direct first, then proxy
ex = None
for px in [None, {'http': PROXY, 'https': PROXY}]:
    try:
        conf = {'options': {'defaultType': 'future'}, 'timeout': 10000}
        if px:
            conf['proxies'] = px
        test_ex = ccxt.binance(conf)
        test_ex.load_markets()
        print(f"Connected to Binance successfully! (proxy={px is not None})")
        ex = test_ex
        break
    except Exception as e:
        print(f"Failed with proxy={px is not None}: {e}")

if ex is None:
    print("Could not connect to Binance via ccxt.")
else:
    print(f"Available symbols count: {len(ex.symbols)}")
    for sym_check in ['SNDK/USDT:USDT', 'MU/USDT:USDT', 'BTC/USDT:USDT', 'ETH/USDT:USDT']:
        if sym_check in ex.symbols:
            print(f"  Found: {sym_check}")
            # Try fetch 5m ohlcv
            c = ex.fetch_ohlcv(sym_check, timeframe='5m', limit=5)
            print(f"    Sample 5m: {c[-1]}")
