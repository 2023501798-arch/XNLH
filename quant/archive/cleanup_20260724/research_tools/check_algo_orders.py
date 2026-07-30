"""检查Binance条件委托（algo orders）"""
import sys, os, json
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

print('=== Checking algo orders (STOP_MARKET/TAKE_PROFIT_MARKET) ===')

# 使用私有API检查条件单
for sym in ['BTCUSDT', 'ETHUSDT', 'ZECUSDT']:
    try:
        # 检查 OCO 单
        result = ex.private_get_open_orders({'symbol': sym, 'type': 'STOP_MARKET'})
        orders = result.get('data', [])
        print(f'{sym} STOP_MARKET: {len(orders)} orders')
        for o in orders:
            print(f"  orderId={o.get('orderId')} side={o.get('side')} stopPrice={o.get('stopPrice')} price={o.get('price')} status={o.get('status')}")

        result = ex.private_get_open_orders({'symbol': sym, 'type': 'TAKE_PROFIT_MARKET'})
        orders = result.get('data', [])
        print(f'{sym} TAKE_PROFIT_MARKET: {len(orders)} orders')
        for o in orders:
            print(f"  orderId={o.get('orderId')} side={o.get('side')} stopPrice={o.get('stopPrice')} price={o.get('price')} status={o.get('status')}")

        result = ex.private_get_open_orders({'symbol': sym, 'type': 'TRAILING_STOP_MARKET'})
        orders = result.get('data', [])
        print(f'{sym} TRAILING_STOP_MARKET: {len(orders)} orders')
        for o in orders:
            print(f"  orderId={o.get('orderId')} side={o.get('side')} stopPrice={o.get('stopPrice')} price={o.get('price')} status={o.get('status')}")

    except Exception as e:
        print(f'{sym}: Error - {e}')
    print()

print('=== Checking all open orders ===')
for sym in ['BTCUSDT', 'ETHUSDT', 'ZECUSDT']:
    try:
        result = ex.private_get_open_orders({'symbol': sym})
        orders = result.get('data', [])
        print(f'{sym}: {len(orders)} total open orders')
        for o in orders:
            print(f"  orderId={o.get('orderId')} type={o.get('type')} side={o.get('side')} stopPrice={o.get('stopPrice')} price={o.get('price')} status={o.get('status')}")
    except Exception as e:
        print(f'{sym}: Error - {e}')
    print()
