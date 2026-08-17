import sys
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, '/opt/xnlh/quant')
import os
import sqlite3
from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')
from trading.exchange import ExchangeAdapter

print("==================== [1] SYSTEMD & PROCESS STATUS ====================")
os.system("systemctl status xnlh-real --no-pager -l | head -15")

print("\n==================== [2] RECENT LIVE TRADING LOGS ====================")
os.system("tail -25 /opt/xnlh/data/logs/trading.log")

print("\n==================== [3] BINANCE REAL-TIME EXCHANGE AUDIT ====================")
try:
    ex = ExchangeAdapter(api_key=os.getenv('BINANCE_API_KEY'), api_secret=os.getenv('BINANCE_API_SECRET'), testnet=False)
    bal = ex.get_balance()
    print(f"Equity: Wallet={bal['total']:.2f} USDT | Margin={bal['margin']:.2f} USDT | Free={bal['free']:.2f} USDT")
    
    pos = ex.get_positions()
    print(f"Active Positions: {len(pos) if pos else 0}")
    if pos:
        for sym, p in pos.items():
            price = ex.get_price(sym)
            print(f"  -> [{sym}] {p['side'].upper()} {p['quantity']} @ entry {p['entry_price']} | Mark/Last: {price} | Unrealized PnL: {p['unrealized_pnl']:+.4f} USDT")
    
    print("\n--- Live Exchange Open Orders ---")
    for sym in ['SNDK', 'SPCX']:
        ccxt_sym = ex._ccxt_symbol(sym)
        regs = ex.exchange.fetch_open_orders(ccxt_sym)
        try:
            stops = ex.exchange.fetch_open_orders(ccxt_sym, params={"stop": True})
        except Exception:
            stops = []
        print(f"  [{sym}] Regular Limit/TP Orders: {len(regs)} | Conditional Stop/SL Orders: {len(stops)}")
        for o in regs:
            print(f"    - REGULAR: ID={o['id']} {o['side'].upper()} {o['amount']} @ {o['price']} ({o['type']})")
        for o in stops:
            print(f"    - STOP SL: ID={o['id']} {o['side'].upper()} stopPrice={o.get('stopPrice')} ({o['type']})")
except Exception as e:
    print(f"Binance audit error: {e}")

print("\n==================== [4] DATABASE STATE AUDIT ====================")
try:
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    cur = conn.cursor()
    print("--- shadow_state keys ---")
    for r in cur.execute("SELECT key, value FROM shadow_state").fetchall():
        print(f"  {r[0]}: {r[1]}")
    conn.close()
except Exception as e:
    print(f"DB audit error: {e}")
