"""使用ccxt取消条件单"""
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

print(f'Trying to cancel order {order_id}...')

# 方法1: 使用cancel_order with params
try:
    result = ex.cancel_order(order_id, sym, params={'origClientOrderId': order_id})
    print(f'Method 1 result: {result}')
except Exception as e:
    print(f'Method 1 error: {e}')

# 方法2: 使用cancel_all_orders_with_params
try:
    result = ex.cancel_all_orders_with_params(sym, {'stop': True})
    print(f'Method 2 result: {result}')
except Exception as e:
    print(f'Method 2 error: {e}')

# 方法3: 直接调用Binance API
try:
    result = ex.privateDeleteAlgoOrder({'algoId': order_id, 'instId': 'ZEC-USDT-SWAP'})
    print(f'Method 3 result: {result}')
except Exception as e:
    print(f'Method 3 error: {e}')

# 验证
print()
print('=== Verification ===')
try:
    orders = ex.fetch_open_orders(sym, params={'stop': True})
    print(f'{sym}: {len(orders)} stop orders remaining')
    for o in orders:
        print(f"  id={o['id']} type={o['type']} side={o['side']} trigger={o.get('triggerPrice', 'N/A')}")
except Exception as e:
    print(f'Error: {e}')
