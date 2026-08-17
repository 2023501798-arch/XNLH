import sys
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, '/opt/xnlh/quant')
import os
import sqlite3
import pandas as pd
from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')
from trading.exchange import ExchangeAdapter

print("=== 1. SYSTEM SERVICE & RESOURCE CHECK ===")
os.system("systemctl is-active xnlh-real xnlh-dashboard")

print("\n=== 2. BINANCE LIVE ACCOUNT & POSITION ===")
try:
    ex = ExchangeAdapter(api_key=os.getenv('BINANCE_API_KEY'), api_secret=os.getenv('BINANCE_API_SECRET'), testnet=False)
    bal = ex.get_balance()
    print(f"Total Balance: {bal['total']:.2f} USDT | Margin: {bal['margin']:.2f} USDT | Free: {bal['free']:.2f} USDT")
    
    pos = ex.get_positions()
    print(f"Active Positions count: {len(pos) if pos else 0}")
    if pos:
        for sym, p in pos.items():
            print(f"  [{sym}] Side: {p['side']} | Qty: {p['quantity']} | Entry: {p['entry_price']} | Unrealized PnL: {p['unrealized_pnl']:+.4f}")
            
    print("\n=== 3. BINANCE OPEN ORDERS & STOP ORDERS ===")
    for sym in ['SNDK', 'SPCX']:
        ccxt_sym = ex._ccxt_symbol(sym)
        # Regular orders
        reg_orders = ex.exchange.fetch_open_orders(ccxt_sym)
        print(f"[{sym}] Regular Open Orders ({len(reg_orders)}):")
        for o in reg_orders:
            print(f"  - ID: {o['id']} | Type: {o['type']} | Side: {o['side']} | Price: {o['price']} | Qty: {o['amount']} | Status: {o['status']}")
            
        # Conditional / Stop orders
        try:
            stop_orders = ex.exchange.fetch_open_orders(ccxt_sym, params={"stop": True})
            print(f"[{sym}] Conditional Stop Orders ({len(stop_orders)}):")
            for o in stop_orders:
                print(f"  - ID: {o['id']} | Type: {o['type']} | Side: {o['side']} | StopPrice: {o.get('stopPrice')} | Status: {o['status']}")
        except Exception as e:
            print(f"[{sym}] Fetch stop orders error: {e}")
except Exception as e:
    print(f"Exchange probe error: {e}")

print("\n=== 4. DATABASE RECENT TRADES & EVENTS ===")
try:
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    cur = conn.cursor()
    print("--- Recent Trades ---")
    for r in cur.execute("SELECT ts, symbol, direction, entry_price, exit_price, exit_type, pnl, fee_total FROM trades ORDER BY rowid DESC LIMIT 5").fetchall():
        print(f"  {r}")
    print("--- Shadow State Keys ---")
    for r in cur.execute("SELECT key, value FROM shadow_state").fetchall():
        print(f"  {r[0]}: {r[1]}")
    conn.close()
except Exception as e:
    print(f"DB probe error: {e}")
