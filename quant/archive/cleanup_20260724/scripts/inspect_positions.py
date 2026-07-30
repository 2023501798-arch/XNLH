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
    
    positions = [p for p in exchange.fetch_positions() if float(p.get('contracts', 0)) > 0]
    print("--- Active Positions on Binance ---")
    pprint.pprint(positions)

if __name__ == '__main__':
    main()
