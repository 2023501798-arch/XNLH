import os
import ccxt
from dotenv import load_dotenv

def main():
    # Load dotenv from remote path first, fallback to local if not exists
    env_path = '/opt/xnlh/.env' if os.path.exists('/opt/xnlh/.env') else '.env'
    load_dotenv(env_path)
    
    exchange = ccxt.binance({
        'apiKey': os.getenv('BINANCE_API_KEY'),
        'secret': os.getenv('BINANCE_API_SECRET'),
        'options': {'defaultType': 'future'}
    })
    
    print("Attempting to set Binance Futures Position Mode to One-Way Mode (False)...")
    try:
        res = exchange.set_position_mode(False)
        print("Success:", res)
    except Exception as e:
        print("Error occurred while setting position mode:", e)
        print("Please log in to the Binance App / Web site, go to Futures Settings, and change 'Position Mode' to 'One-Way Mode' manually.")

if __name__ == '__main__':
    main()
