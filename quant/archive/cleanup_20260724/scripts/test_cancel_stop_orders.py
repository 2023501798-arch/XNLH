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
    print(f"Fetching open orders for {symbol} on Binance Futures...")
    try:
        orders = exchange.fetch_open_orders(symbol)
        print(f"Found {len(orders)} open orders:")
        for o in orders:
            print(f"Order ID: {o['id']} | Type: {o['type']} | Side: {o['side']} | Price: {o.get('price')} | StopPrice: {o.get('stopPrice')} | Status: {o['status']}")
            
        print("\nAttempting standard cancel_all_orders...")
        try:
            res = exchange.cancel_all_orders(symbol)
            print("Standard cancel_all_orders result:")
            pprint.pprint(res)
        except Exception as e:
            print("Standard cancel_all_orders failed:", e)
            
        # Re-fetch open orders to see if any stop orders remain
        orders = exchange.fetch_open_orders(symbol)
        print(f"\nRemaining open orders after standard cancel: {len(orders)}")
        for o in orders:
            print(f"Order ID: {o['id']} | Type: {o['type']} | Status: {o['status']}")
            
            # If standard cancel failed to clear it, try cancelling individually
            print(f"Attempting to cancel individual order {o['id']}...")
            try:
                cancel_res = exchange.cancel_order(o['id'], symbol)
                print("Cancel success:", cancel_res.get('id'))
            except Exception as individual_err:
                print("Individual cancel failed:", individual_err)
                
    except Exception as e:
        print("Error:", e)

if __name__ == '__main__':
    main()
