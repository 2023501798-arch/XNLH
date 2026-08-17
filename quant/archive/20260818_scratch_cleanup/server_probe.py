import sys
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, '/opt/xnlh/quant')
import sqlite3, os
import pandas as pd
from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')
from trading.exchange import ExchangeAdapter
from trading.strategy_config import SYMBOL_CONFIG, LEVERAGE

print('=== 1. LATEST 1H BARS IN alpha_os.db ===')
conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
for sym in ['SNDK', 'SPCX']:
    df = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts DESC LIMIT 3", conn)
    print(f'[{sym}]')
    print(df.to_string(index=False))
conn.close()

print('\n=== 2. BINANCE API & ACCOUNT BALANCE ===')
try:
    api_key = os.getenv('BINANCE_API_KEY', '')
    api_secret = os.getenv('BINANCE_API_SECRET', '')
    ex = ExchangeAdapter(api_key=api_key, api_secret=api_secret, testnet=False)
    bal = ex.get_balance()
    if bal:
        print('Binance Futures API Connect: SUCCESS')
        print(f'Wallet Balance (Total): {bal["total"]:.2f} USDT')
        print(f'Margin Balance (M2M):   {bal["margin"]:.2f} USDT')
        print(f'Free Margin:            {bal["free"]:.2f} USDT')
    else:
        print('Balance returned None')
    
    pos = ex.get_positions()
    print(f'Active Positions on Exchange: {len(pos) if pos else 0}')
    if pos:
        for sym, p in pos.items():
            print(f'  - {sym}: {p["side"]} {p["quantity"]} @ {p["entry_price"]} (unrealized PnL: {p["unrealized_pnl"]})')
except Exception as e:
    print(f'Exchange check error: {e}')

print('\n=== 3. CONFIG & LEVERAGE CHECK ===')
print(f'Symbols Config: {SYMBOL_CONFIG}')
print(f'Leverage: {LEVERAGE}')

print('\n=== 4. TELEGRAM ALERT MODULE CHECK ===')
tok = os.getenv('TELEGRAM_BOT_TOKEN', '')
cid = os.getenv('TELEGRAM_CHAT_ID', '')
print(f'Bot Token Loaded: {"YES (" + tok[:6] + "...)" if tok else "NO"}')
print(f'Chat ID Loaded:   {"YES (" + str(cid) + ")" if cid else "NO"}')
