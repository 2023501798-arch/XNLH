#!/usr/bin/env python3
"""Check what CCXT returns for OI history."""
import ccxt
import json

exchange = ccxt.binance({'options': {'defaultType': 'future'}})

for sym, symbol in [('BTC', 'BTC/USDT:USDT'), ('HYPE', 'HYPE/USDT:USDT'), ('ZEC', 'ZEC/USDT:USDT')]:
    data = exchange.fetch_open_interest_history(symbol, timeframe='1h', limit=3)
    print(f"\n=== {sym} ({symbol}) ===")
    for item in data:
        print(f"  {json.dumps(item, default=str)}")
