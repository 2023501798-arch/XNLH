import sys
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, '/opt/xnlh/quant')
import os
import sqlite3
import pandas as pd
from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')
from trading.exchange import ExchangeAdapter

print("=== [1] TRADING_LOG RECENT TRADES ===")
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
trades_df = pd.read_sql("SELECT ts, symbol, direction, entry_price, exit_price, exit_type, pnl, pnl_pct, fee_total FROM trades ORDER BY rowid DESC LIMIT 5", conn)
print(trades_df.to_string(index=False))
conn.close()

print("\n=== [2] BINANCE LIVE ACCOUNT & CLEANUP STATUS ===")
try:
    ex = ExchangeAdapter(api_key=os.getenv('BINANCE_API_KEY'), api_secret=os.getenv('BINANCE_API_SECRET'), testnet=False)
    bal = ex.get_balance()
    pos = ex.get_positions()
    print(f"Total Balance: {bal['total']:.2f} USDT | Margin Balance: {bal['margin']:.2f} USDT | Free Margin: {bal['free']:.2f} USDT")
    print(f"Active Positions: {len(pos) if pos else 0}")
    
    # Check open orders on exchange
    for s in ['SNDK', 'SPCX']:
        regs = ex.exchange.fetch_open_orders(ex._ccxt_symbol(s))
        try:
            stops = ex.exchange.fetch_open_orders(ex._ccxt_symbol(s), params={"stop": True})
        except Exception:
            stops = []
        print(f"  [{s}] Open Limit Orders: {len(regs)}, Open Stop Orders: {len(stops)}")
except Exception as e:
    print(f"Exchange check error: {e}")
