"""
Close all positions on Binance Futures.
Cancel all conditional orders, then market-close all positions.

Usage: python /tmp/close_all_positions.py
       python /tmp/close_all_positions.py --dry-run   (preview only, no execution)
"""
import sys
sys.path.insert(0, '/opt/xnlh')
import os
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')

import ccxt
import time

api_key = os.environ.get('BINANCE_API_KEY', '')
api_secret = os.environ.get('BINANCE_API_SECRET', '')

exchange = ccxt.binance({
    'enableRateLimit': True,
    'timeout': 10000,
    'options': {
        'defaultType': 'future',
        'warnOnFetchOpenOrdersWithoutSymbol': False,
    },
    'apiKey': api_key,
    'secret': api_secret,
})

DRY_RUN = '--dry-run' in sys.argv

print("=" * 70)
print("CLOSE ALL POSITIONS" + (" [DRY RUN]" if DRY_RUN else ""))
print("=" * 70)

# Step 1: Fetch current positions
positions = exchange.fetch_positions()
open_pos = [p for p in positions if abs(float(p.get('contracts', 0) or 0)) > 0]

if not open_pos:
    print("\n  No open positions. Nothing to close.")
    sys.exit(0)

print(f"\n  Found {len(open_pos)} open position(s):")
for p in open_pos:
    symbol = p.get('symbol', 'N/A')
    side = p.get('side', 'N/A')
    contracts = float(p.get('contracts', 0) or 0)
    entry = float(p.get('entryPrice', 0) or 0)
    mark = float(p.get('markPrice', 0) or 0)
    unrealized = float(p.get('unrealizedPnl', 0) or 0)
    print(f"    {symbol} {side} size={contracts} entry={entry} mark={mark} pnl={unrealized:.4f}")

# Step 2: Cancel all open orders (SL/TP conditional orders)
print(f"\n{'='*70}")
print("Step 1: Cancel all conditional orders (SL/TP)")
print(f"{'='*70}")

symbols_to_close = set()
for p in open_pos:
    symbols_to_close.add(p['symbol'])

for sym in symbols_to_close:
    try:
        orders = exchange.fetch_open_orders(sym)
        if orders:
            print(f"\n  {sym}: {len(orders)} open order(s) to cancel")
            for o in orders:
                print(f"    Cancel: {o.get('id')} {o.get('side')} {o.get('type')} qty={o.get('amount')}")
                if not DRY_RUN:
                    exchange.cancel_order(o['id'], sym)
                    time.sleep(0.3)
            print(f"    -> Cancelled.")
        else:
            print(f"\n  {sym}: No open orders.")
    except Exception as e:
        print(f"  {sym}: Cancel orders error: {e}")

# Step 3: Market close all positions
print(f"\n{'='*70}")
print("Step 2: Market close all positions")
print(f"{'='*70}")

for p in open_pos:
    symbol = p['symbol']
    side = p['side']  # 'long' or 'short'
    contracts = abs(float(p.get('contracts', 0) or 0))
    entry = float(p.get('entryPrice', 0) or 0)
    mark = float(p.get('markPrice', 0) or 0)
    unrealized = float(p.get('unrealizedPnl', 0) or 0)
    
    # To close a LONG, we sell. To close a SHORT, we buy.
    close_side = 'sell' if side == 'long' else 'buy'
    
    print(f"\n  {symbol}:")
    print(f"    Position:  {side} {contracts} contracts")
    print(f"    Entry:     {entry}")
    print(f"    Mark:      {mark}")
    print(f"    Unrealized: {unrealized:.4f} USDT")
    print(f"    Close order: {close_side.upper()} {contracts} @ MARKET (reduceOnly)")
    
    if DRY_RUN:
        print(f"    -> [DRY RUN] Skipped.")
        continue
    
    try:
        result = exchange.create_market_order(
            symbol, close_side, contracts, None,
            {'reduceOnly': True}
        )
        
        filled = float(result.get('filled', 0) or 0)
        avg_price = float(result.get('average', 0) or 0)
        fee = float(result.get('fee', {}).get('cost', 0) or 0) if result.get('fee') else 0
        
        # Calculate realized PnL
        if side == 'short':
            realized = (entry - avg_price) * filled
        else:
            realized = (avg_price - entry) * filled
        
        print(f"    -> FILLED: {filled} @ {avg_price}")
        print(f"    -> Fee: {fee}")
        print(f"    -> Realized PnL: {realized:.4f} USDT")
        
        time.sleep(1)  # Rate limit
        
    except Exception as e:
        print(f"    -> ERROR: {e}")

# Step 4: Verify
if not DRY_RUN:
    print(f"\n{'='*70}")
    print("Step 3: Verify - check positions after close")
    print(f"{'='*70}")
    
    time.sleep(2)  # Wait for settlement
    
    positions = exchange.fetch_positions()
    open_pos = [p for p in positions if abs(float(p.get('contracts', 0) or 0)) > 0]
    
    if open_pos:
        print(f"\n  WARNING: {len(open_pos)} position(s) still open!")
        for p in open_pos:
            print(f"    {p.get('symbol')} {p.get('side')} {p.get('contracts')}")
    else:
        print("\n  All positions closed successfully.")
    
    # Show final balance
    balance = exchange.fetch_balance()
    usdt = balance.get('USDT', {})
    print(f"\n  Final Balance:")
    print(f"    Total USDT: {usdt.get('total', 0)}")
    print(f"    Free USDT:  {usdt.get('free', 0)}")

print(f"\n{'='*70}")
print("DONE")
print(f"{'='*70}")
