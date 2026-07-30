"""检查并取消所有条件委托"""
import sys, os
sys.path.insert(0, '/opt/xnlh')
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'
from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')

from ccxt import binance

api_key = os.getenv('BINANCE_API_KEY')
api_secret = os.getenv('BINANCE_API_SECRET')

ex = binance({
    'apiKey': api_key,
    'secret': api_secret,
    'options': {'defaultType': 'future'},
})

print('=== Checking all open orders ===')
for sym in ['BTC/USDT:USDT', 'ETH/USDT:USDT', 'ZEC/USDT:USDT']:
    try:
        orders = ex.fetch_open_orders(sym)
        print(f'{sym}: {len(orders)} open orders')
        for o in orders:
            print(f"  id={o['id']} type={o['type']} side={o['side']} amount={o['amount']} trigger={o.get('triggerPrice', 'N/A')}")
    except Exception as e:
        print(f'{sym}: Error - {e}')

print()
print('=== Cancelling all orders ===')
for sym in ['BTC/USDT:USDT', 'ETH/USDT:USDT', 'ZEC/USDT:USDT']:
    try:
        orders = ex.fetch_open_orders(sym)
        for o in orders:
            try:
                ex.cancel_order(o['id'], sym)
                print(f'  Cancelled: {sym} {o["id"]} {o["type"]} {o["side"]}')
            except Exception as e:
                print(f'  Failed to cancel {o["id"]}: {e}')
    except Exception as e:
        print(f'  Error fetching orders for {sym}: {e}')

print()
print('=== Checking positions ===')
try:
    positions = ex.fetch_positions()
    found = False
    for p in positions:
        if abs(float(p.get('contracts', 0))) > 0:
            found = True
            print(f"  {p['symbol']} {p['side']} {p['contracts']} @ {p.get('entryPrice')}")
    if not found:
        print('  No active positions')
except Exception as e:
    print(f'  Error: {e}')

print()
print('=== Verification ===')
for sym in ['BTC/USDT:USDT', 'ETH/USDT:USDT', 'ZEC/USDT:USDT']:
    try:
        orders = ex.fetch_open_orders(sym)
        print(f'{sym}: {len(orders)} orders remaining')
    except Exception as e:
        print(f'{sym}: Error - {e}')
