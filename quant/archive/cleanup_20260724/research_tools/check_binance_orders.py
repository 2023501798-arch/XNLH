"""检查Binance条件委托和持仓"""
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

symbols = ['BTC/USDT:USDT', 'ETH/USDT:USDT', 'ZEC/USDT:USDT']
for sym in symbols:
    try:
        orders = ex.fetch_open_orders(sym)
        print(f'{sym}: {len(orders)} open orders')
        for o in orders:
            trigger = o.get('triggerPrice') or o.get('price', 'N/A')
            print(f"  {o['type']} {o['side']} {o['amount']} @ trigger={trigger}")
    except Exception as e:
        print(f'{sym}: Error - {e}')

print()
print('=== Positions ===')
try:
    positions = ex.fetch_positions()
    found = False
    for p in positions:
        if abs(float(p.get('contracts', 0))) > 0:
            found = True
            print(f"{p['symbol']} {p['side']} {p['contracts']} @ entry={p.get('entryPrice')}")
    if not found:
        print('No active positions')
except Exception as e:
    print(f'Error: {e}')
