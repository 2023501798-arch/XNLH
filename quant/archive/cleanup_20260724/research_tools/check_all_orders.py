"""检查Binance所有订单"""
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

print('=== Fetching ALL open orders ===')
for sym in ['BTC/USDT:USDT', 'ETH/USDT:USDT', 'ZEC/USDT:USDT']:
    try:
        orders = ex.fetch_open_orders(sym, params={'stop': True})
        print(f'{sym} (stop): {len(orders)} orders')
        for o in orders:
            print(f"  id={o['id']} type={o['type']} side={o['side']} amount={o['amount']} trigger={o.get('triggerPrice', 'N/A')} price={o.get('price', 'N/A')}")
    except Exception as e:
        print(f'{sym} (stop): Error - {e}')

    try:
        orders = ex.fetch_open_orders(sym)
        print(f'{sym} (regular): {len(orders)} orders')
        for o in orders:
            print(f"  id={o['id']} type={o['type']} side={o['side']} amount={o['amount']} price={o.get('price', 'N/A')}")
    except Exception as e:
        print(f'{sym} (regular): Error - {e}')
    print()

print('=== Fetching all orders (not just open) ===')
for sym in ['BTC/USDT:USDT', 'ETH/USDT:USDT', 'ZEC/USDT:USDT']:
    try:
        orders = ex.fetch_orders(sym, params={'stop': True})
        open_orders = [o for o in orders if o['status'] == 'open']
        print(f'{sym}: {len(open_orders)} open stop orders out of {len(orders)} total')
        for o in open_orders:
            print(f"  id={o['id']} type={o['type']} side={o['side']} amount={o['amount']} trigger={o.get('triggerPrice', 'N/A')} price={o.get('price', 'N/A')}")
    except Exception as e:
        print(f'{sym}: Error - {e}')
    print()
