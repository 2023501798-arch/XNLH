import sys
sys.path.insert(0, '/opt/xnlh')
import os
from dotenv import load_dotenv

load_dotenv('/opt/xnlh/.env')

from trading.exchange import ExchangeAdapter

def test_tp():
    api_key = os.getenv('BINANCE_API_KEY')
    api_secret = os.getenv('BINANCE_API_SECRET')

    ex = ExchangeAdapter(api_key=api_key, api_secret=api_secret, testnet=False)

    symbol = 'ZEC'
    ccxt_symbol = ex._ccxt_symbol(symbol)

    print("=== Testing ZEC Take Profit order submission ===")
    try:
        # Try submitting without reduceOnly if reduceOnly fails
        params = {}
        res = ex.exchange.create_order(
            symbol=ccxt_symbol,
            type='LIMIT',
            side='buy',
            amount=0.405,
            price=460.00,
            params=params
        )
        print("Success without reduceOnly:", res)
        # Clean up test order
        ex.exchange.cancel_order(res['id'], ccxt_symbol)
        print("Cancelled test order successfully!")
    except Exception as e:
        print("Failed without reduceOnly:", e)

if __name__ == '__main__':
    test_tp()
