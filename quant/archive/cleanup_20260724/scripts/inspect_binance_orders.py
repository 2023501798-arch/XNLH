import os
import ccxt
import pprint
from dotenv import load_dotenv

def main():
    env_path = '/opt/xnlh/.env' if os.path.exists('/opt/xnlh/.env') else '.env'
    load_dotenv(env_path)
    
    exchange = ccxt.binance({
        'apiKey': os.getenv('BINANCE_API_KEY'),
        'secret': os.getenv('BINANCE_API_SECRET'),
        'options': {'defaultType': 'future'}
    })
    
    symbol = 'ZEC/USDT:USDT'
    print(f"--- Fetching all orders using custom API methods on {symbol} ---")
    try:
        # 1. Try fapiPrivateGetOpenOrders (Binance specific private API for all open orders)
        print("\n1. Calling fapiPrivateGetOpenOrders (Binance direct)...")
        raw_open_orders = exchange.fapiPrivateGetOpenOrders({'symbol': 'ZECUSDT'})
        print(f"Raw open orders count: {len(raw_open_orders)}")
        for o in raw_open_orders:
            pprint.pprint({
                'orderId': o.get('orderId'),
                'symbol': o.get('symbol'),
                'status': o.get('status'),
                'type': o.get('type'),
                'side': o.get('side'),
                'stopPrice': o.get('stopPrice'),
                'workingType': o.get('workingType'),
                'origType': o.get('origType')
            })
            
        # 2. Try fapiPrivateGetOpenOrderList (If it exists)
        # In Binance Futures, STOP_MARKET and other trigger orders are indeed returned by GET /fapi/v1/openOrders.
        # But if the symbol is not passed or if CCXT filters it differently?
        # Let's see if we can call DELETE /fapi/v1/allOpenOrders directly via fapiPrivateDeleteAllOpenOrders
        if raw_open_orders:
            print("\n2. Found open orders! Attempting to delete all open orders using fapiPrivateDeleteAllOpenOrders...")
            del_res = exchange.fapiPrivateDeleteAllOpenOrders({'symbol': 'ZECUSDT'})
            print("Delete all response:")
            pprint.pprint(del_res)
        else:
            print("\nNo open orders returned by fapiPrivateGetOpenOrders.")
            
    except Exception as e:
        print("Error during inspection:", e)

if __name__ == '__main__':
    main()
