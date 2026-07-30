import sys
sys.path.insert(0, '/opt/xnlh')
import os
from dotenv import load_dotenv

load_dotenv('/opt/xnlh/.env')

from trading.exchange import ExchangeAdapter

def check_pos():
    api_key = os.getenv('BINANCE_API_KEY')
    api_secret = os.getenv('BINANCE_API_SECRET')

    ex = ExchangeAdapter(api_key=api_key, api_secret=api_secret, testnet=False)

    bal = ex.get_balance()
    margin = bal.get('margin', 0) if bal else 0
    print(f"=== 当前合约账户总权益: {margin:.2f} USDT ===")

    positions = ex.get_positions()
    print(f"=== 当前活动持仓数量: {len(positions) if positions else 0} ===")
    if positions:
        for sym, pos in positions.items():
            print(f"Raw position dict for {sym}:", pos)

if __name__ == '__main__':
    check_pos()
