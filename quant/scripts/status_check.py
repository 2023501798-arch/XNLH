import sys
sys.path.insert(0, '/opt/xnlh')
import os
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')

import ccxt
import sqlite3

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

print("=" * 60)
print("EXCHANGE STATUS CHECK")
print("=" * 60)

# 1. Check positions
positions = exchange.fetch_positions()
open_pos = [p for p in positions if abs(float(p.get('contracts', 0) or 0)) > 0]

if open_pos:
    print(f"\nOPEN POSITIONS: {len(open_pos)}")
    for p in open_pos:
        print(f"  {p.get('symbol')} {p.get('side')} size={p.get('contracts')} entry={p.get('entryPrice')}")
else:
    print("\nOPEN POSITIONS: 0 (all flat)")

# 2. Check open orders
orders = exchange.fetch_open_orders()
if orders:
    print(f"\nOPEN ORDERS: {len(orders)}")
    for o in orders:
        print(f"  {o.get('symbol')} {o.get('side')} {o.get('type')} qty={o.get('amount')} price={o.get('price')}")
else:
    print("\nOPEN ORDERS: 0")

# 3. Check balance
balance = exchange.fetch_balance()
usdt = balance.get('USDT', {})
print(f"\nBALANCE:")
print(f"  Total: {usdt.get('total', 0)} USDT")
print(f"  Free:  {usdt.get('free', 0)} USDT")
print(f"  Used:  {usdt.get('used', 0)} USDT")

# 4. Check DB state
print(f"\n{'='*60}")
print("DATABASE STATE")
print("=" * 60)

conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')

# Check shadow_state for position info
state = conn.execute("SELECT * FROM shadow_state").fetchall()
print(f"\nshadow_state ({len(state)} rows):")
for s in state:
    print(f"  {s}")

# Check shadow_positions
sp = conn.execute("SELECT * FROM shadow_positions").fetchall()
print(f"\nshadow_positions ({len(sp)} rows):")
for s in sp:
    print(f"  {s}")

# Check active_stop_orders
aso = conn.execute("SELECT * FROM active_stop_orders").fetchall()
print(f"\nactive_stop_orders ({len(aso)} rows):")
for s in aso:
    print(f"  {s}")

# Latest trades
trades = conn.execute("SELECT ts, symbol, direction, entry_price, exit_price, exit_type, pnl FROM trades ORDER BY ts DESC LIMIT 5").fetchall()
print(f"\nLatest 5 trades:")
for t in trades:
    print(f"  {t}")

conn.close()
