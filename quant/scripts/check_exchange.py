#!/usr/bin/env python3
"""Check actual exchange position and open orders."""
import ccxt
import os
from dotenv import load_dotenv

load_dotenv('/opt/xnlh/.env')

api_key = os.environ.get('BINANCE_API_KEY')
api_secret = os.environ.get('BINANCE_API_SECRET')

ex = ccxt.binance({
    'apiKey': api_key,
    'secret': api_secret,
    'options': {'defaultType': 'future'}
})

symbols = ['BTC/USDT:USDT', 'HYPE/USDT:USDT', 'ZEC/USDT:USDT']

# Check positions
print("=== Positions ===")
try:
    pos = ex.fetch_positions(symbols)
    for p in pos:
        contracts = float(p.get('contracts', 0) or 0)
        if contracts > 0:
            print(f"  {p['symbol']} side={p['side']} size={contracts} entry={p['entryPrice']} unrealized={p.get('unrealizedPnl', 'N/A')}")
    if not any(float(p.get('contracts', 0) or 0) > 0 for p in pos):
        print("  No open positions")
except Exception as e:
    print(f"  Error fetching positions: {e}")

# Check open orders (regular)
print("\n=== Regular Open Orders ===")
for sym in symbols:
    try:
        orders = ex.fetch_open_orders(sym)
        for o in orders:
            print(f"  {sym}: id={o['id']} type={o['type']} side={o['side']} price={o.get('price', 'N/A')} amount={o['amount']} reduceOnly={o.get('reduceOnly', False)} stopPrice={o.get('stopPrice', 'N/A')}")
        if not orders:
            print(f"  {sym}: No regular orders")
    except Exception as e:
        print(f"  {sym}: Error: {e}")

# Check stop orders (conditional)
print("\n=== Stop/Conditional Orders ===")
for sym in symbols:
    try:
        orders = ex.fetch_open_orders(sym, params={'stop': True})
        for o in orders:
            print(f"  {sym}: id={o['id']} type={o['type']} side={o['side']} price={o.get('price', 'N/A')} amount={o['amount']} reduceOnly={o.get('reduceOnly', False)} stopPrice={o.get('stopPrice', 'N/A')}")
        if not orders:
            print(f"  {sym}: No stop orders")
    except Exception as e:
        print(f"  {sym}: Error: {e}")

# Check balance
print("\n=== Balance ===")
try:
    bal = ex.fetch_balance()
    usdt = bal.get('USDT', {})
    print(f"  USDT total={usdt.get('total', 'N/A')} free={usdt.get('free', 'N/A')} used={usdt.get('used', 'N/A')}")
except Exception as e:
    print(f"  Error: {e}")
