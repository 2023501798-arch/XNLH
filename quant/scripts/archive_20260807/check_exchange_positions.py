"""
Check actual positions on Binance Futures exchange
"""
import sys
sys.path.insert(0, '/opt/xnlh')
import os
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')

import ccxt

api_key = os.environ.get('BINANCE_API_KEY', '')
api_secret = os.environ.get('BINANCE_API_SECRET', '')

exchange = ccxt.binance({
    'enableRateLimit': True,
    'timeout': 10000,
    'options': {'defaultType': 'future'},
    'apiKey': api_key,
    'secret': api_secret,
})

print("=" * 70)
print("ACTUAL Binance Futures Positions")
print("=" * 70)

# Check positions
positions = exchange.fetch_positions()
open_pos = [p for p in positions if abs(float(p.get('contracts', 0) or 0)) > 0]

if open_pos:
    print(f"\nFound {len(open_pos)} open position(s):")
    for p in open_pos:
        symbol = p.get('symbol', 'N/A')
        side = p.get('side', 'N/A')
        contracts = float(p.get('contracts', 0) or 0)
        entry = float(p.get('entryPrice', 0) or 0)
        mark = float(p.get('markPrice', 0) or 0)
        unrealized = float(p.get('unrealizedPnl', 0) or 0)
        notional = abs(contracts * mark)
        
        print(f"\n  Symbol:     {symbol}")
        print(f"  Side:       {side}")
        print(f"  Size:       {contracts}")
        print(f"  Entry:      {entry}")
        print(f"  Mark:       {mark}")
        print(f"  Notional:   {notional:.2f} USDT")
        print(f"  Unrealized: {unrealized:.4f} USDT")
        print(f"  PnL%:       {unrealized/(abs(contracts*entry))*100:.2f}%" if entry > 0 else "")
else:
    print("\n  No open positions on exchange.")

# Check balance
balance = exchange.fetch_balance()
usdt = balance.get('USDT', {})
total = usdt.get('total', 0)
free = usdt.get('free', 0)
used = usdt.get('used', 0)

print(f"\n{'='*70}")
print("Account Balance:")
print(f"  Total USDT: {total}")
print(f"  Free USDT:  {free}")
print(f"  Used USDT:  {used} (margin in positions)")

# Check open orders
orders = exchange.fetch_open_orders()
if orders:
    print(f"\n{'='*70}")
    print(f"Open orders: {len(orders)}")
    for o in orders:
        print(f"  {o.get('symbol')} {o.get('side')} {o.get('type')} qty={o.get('amount')} price={o.get('price')}")
else:
    print(f"\n  No open orders.")
