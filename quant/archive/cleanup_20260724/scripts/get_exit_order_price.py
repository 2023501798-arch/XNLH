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
    
    print("Fetching recent BTC/USDT trades from Binance Futures...")
    try:
        trades = exchange.fetch_my_trades('BTC/USDT:USDT', limit=5)
        for t in trades:
            print(f"Trade ID: {t['id']}")
            print(f"  Time: {t['datetime']}")
            print(f"  Side: {t['side']}")
            print(f"  Price: {t['price']}")
            print(f"  Amount: {t['amount']}")
            print(f"  Cost: {t['cost']} USDT")
            print(f"  Fee: {t.get('fee', {})}")
            print("-" * 40)
    except Exception as e:
        print("Error fetching trades:", e)

if __name__ == '__main__':
    main()
