"""取消ZEC的条件委托"""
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

sym = 'ZEC/USDT:USDT'
order_id = '2000001296042538'

print(f'Cancelling order {order_id} for {sym}...')
try:
    result = ex.cancel_order(order_id, sym)
    print(f'Success: {result}')
except Exception as e:
    print(f'Error: {e}')

print()
print('=== Verification ===')
try:
    orders = ex.fetch_open_orders(sym, params={'stop': True})
    print(f'{sym}: {len(orders)} stop orders remaining')
    for o in orders:
        print(f"  id={o['id']} type={o['type']} side={o['side']} trigger={o.get('triggerPrice', 'N/A')}")
except Exception as e:
    print(f'Error: {e}')
