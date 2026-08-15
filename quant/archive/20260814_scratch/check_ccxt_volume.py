"""
Verify what ccxt.binance fetch_ohlcv actually returns for volume field.
Compare: ccxt API volume vs Binance Vision futures CSV volume vs DB stored volume.

Key question: does ccxt fetch_ohlcv return base volume or quote volume?
"""
import ccxt
import os
import sys

# Create exchange same as live_data.py
config = {
    'enableRateLimit': True,
    'options': {'defaultType': 'future'},
}
if os.name == 'nt':
    config['proxies'] = {
        'http': 'http://127.0.0.1:10808',
        'https': 'http://127.0.0.1:10808',
    }

ex = ccxt.binance(config)

# Fetch a few recent candles
try:
    data = ex.fetch_ohlcv('BTC/USDT:USDT', '1h', limit=5)
    print("=== ccxt fetch_ohlcv BTC/USDT:USDT ===")
    for candle in data:
        ts_ms, o, h, l, c, v = candle
        from datetime import datetime, timezone
        ts = datetime.fromtimestamp(ts_ms/1000, tz=timezone.utc)
        print(f"  {ts}  open={o}  high={h}  low={l}  close={c}  volume={v}")
    
    # Now also fetch the raw API response to see all fields
    print("\n=== Raw API response (first candle) ===")
    raw = ex.fetch_ohlcv_d('BTC/USDT:USDT', '1h', limit=1)
    
except Exception as e:
    print(f"Error: {e}")
    
    # If API blocked, try without proxy
    print("\nTrying without proxy...")
    config2 = {
        'enableRateLimit': True,
        'options': {'defaultType': 'future'},
    }
    ex2 = ccxt.binance(config2)
    try:
        data = ex2.fetch_ohlcv('BTC/USDT:USDT', '1h', limit=5)
        print("=== Without proxy: SUCCESS ===")
        for candle in data:
            ts_ms, o, h, l, c, v = candle
            from datetime import datetime, timezone
            ts = datetime.fromtimestamp(ts_ms/1000, tz=timezone.utc)
            print(f"  {ts}  open={o}  high={h}  low={l}  close={c}  volume={v}")
    except Exception as e2:
        print(f"Also failed without proxy: {e2}")

# Also check: what does Binance API kline endpoint return?
# Binance futures API: GET /fapi/v1/klines
# Returns: [open_time, open, high, low, close, volume, close_time, quote_asset_volume, ...]
# The 6th field (index 5) is volume in BASE asset (e.g. BTC)
# The 8th field (index 7) is quote asset volume (e.g. USDT)
#
# ccxt fetch_ohlcv returns: [timestamp, open, high, low, close, volume]
# where volume = base asset volume (index 5 from API)
#
# BUT: some ccxt versions or configs may return quoteVolume instead!
# Let's check the ccxt source

print("\n=== ccxt binance fetch_ohlcv source code check ===")
import inspect
try:
    source = inspect.getsource(ex.fetch_ohlcv)
    # Look for volume handling
    lines = source.split('\n')
    for i, line in enumerate(lines):
        if 'volume' in line.lower() or 'quote' in line.lower() or 'v' in line.split():
            print(f"  L{i}: {line}")
except Exception as e:
    print(f"  Cannot inspect: {e}")
