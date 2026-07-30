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
    
    print("Fetching raw balance...")
    bal = exchange.fetch_balance()
    
    # Print the USDT asset detail from raw info
    print("\n--- USDT Asset Info ---")
    if 'info' in bal and 'assets' in bal['info']:
        usdt_assets = [a for a in bal['info']['assets'] if a['asset'] == 'USDT']
        if usdt_assets:
            pprint.pprint(usdt_assets[0])
            
    # Print high level bal keys
    print("\n--- High Level Keys ---")
    pprint.pprint({k: v for k, v in bal.items() if k in ['USDT', 'total', 'free', 'used']})
    
    if 'USDT' in bal:
        print("\n--- USDT detail ---")
        pprint.pprint(bal['USDT'])
        
if __name__ == '__main__':
    main()
