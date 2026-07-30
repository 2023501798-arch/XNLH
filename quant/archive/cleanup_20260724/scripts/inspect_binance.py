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
    
    print("Fetching account balance detail...")
    try:
        bal = exchange.fetch_balance()
        # Print total and used balances
        pprint.pprint({k: v for k, v in bal['total'].items() if v > 0})
        
        print("\nFetching recent transfers...")
        # Get transfers
        transfers = exchange.fetch_transfers(limit=5)
        for tr in transfers:
            print(f"Transfer: {tr['timestamp']} | {tr['amount']} {tr['currency']} | From: {tr['fromAccount']} | To: {tr['toAccount']}")
            
        print("\nChecking open positions...")
        positions = exchange.fetch_positions()
        active_pos = [p for p in positions if float(p.get('contracts', 0)) > 0]
        for p in active_pos:
            pprint.pprint({
                'symbol': p['symbol'],
                'side': p['side'],
                'contracts': p['contracts'],
                'entryPrice': p['entryPrice'],
                'unrealizedProfit': p['unrealizedProfit']
            })
    except Exception as e:
        print("Error:", e)

if __name__ == '__main__':
    main()
