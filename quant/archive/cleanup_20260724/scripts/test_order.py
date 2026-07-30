import os
import ccxt
from dotenv import load_dotenv

def main():
    env_path = '/opt/xnlh/.env' if os.path.exists('/opt/xnlh/.env') else '.env'
    load_dotenv(env_path)
    
    exchange = ccxt.binance({
        'apiKey': os.getenv('BINANCE_API_KEY'),
        'secret': os.getenv('BINANCE_API_SECRET'),
        'options': {'defaultType': 'future'}
    })
    
    print("Testing create_market_order on Binance Futures...")
    try:
        # Fetch balance first to verify connectivity
        balance = exchange.fetch_balance()
        print("Balance total:", balance.get('total', {}).get('USDT'))
        
        # Test creating market buy order of 0.001 BTC
        res = exchange.create_market_order(
            symbol='BTC/USDT:USDT',
            side='buy',
            amount=0.001
        )
        print("Success:", res)
    except Exception as e:
        import traceback
        traceback.print_exc()

if __name__ == '__main__':
    main()
