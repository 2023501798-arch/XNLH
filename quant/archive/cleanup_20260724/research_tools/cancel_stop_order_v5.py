"""使用ccxt取消条件单 - 尝试不同参数"""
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

print(f'Trying to cancel stop order {order_id}...')

# 尝试不同的取消方法
methods = [
    lambda: ex.cancel_order(order_id, sym),
    lambda: ex.cancel_order(order_id, sym, params={'origClientOrderId': order_id}),
    lambda: ex.cancel_order(order_id, sym, params={'type': 'STOP_MARKET'}),
    lambda: ex.cancel_order(order_id, sym, params={'orderType': 'STOP_MARKET'}),
    lambda: ex.cancel_stop_order(order_id, sym),
]

for i, method in enumerate(methods, 1):
    try:
        result = method()
        print(f'Method {i} success: {result}')
        break
    except Exception as e:
        print(f'Method {i} error: {e}')

# 尝试使用cancel_all_orders
print()
print('=== Trying cancel_all_orders ===')
try:
    result = ex.cancel_all_orders(sym)
    print(f'cancel_all_orders result: {result}')
except Exception as e:
    print(f'cancel_all_orders error: {e}')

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
