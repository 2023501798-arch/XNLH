import sys
sys.path.insert(0, 'D:/XNLH/quant')
import sqlite3, os
import ccxt

def main():
    print("=" * 60)
    print("      LIVE MARKET & POSITION INSPECTION      ")
    print("=" * 60)
    
    # 1. Fetch live prices from Binance
    try:
        exchange = ccxt.binance({
            'enableRateLimit': True,
            'options': {'defaultType': 'future'},
            'timeout': 5000,
        })
        symbols = ['BTC/USDT:USDT', 'HYPE/USDT:USDT', 'ZEC/USDT:USDT']
        tickers = exchange.fetch_tickers(symbols)
        print("Live Tickers:")
        for s_full, t in tickers.items():
            sym = s_full.split('/')[0]
            print(f"  {sym:5s}: Last = {t['last']}, 24h Change = {t.get('percentage', 0):.2f}%")
    except Exception as e:
        print(f"Error fetching tickers: {e}")

    # 2. Inspect active shadow positions
    db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    print("\nActive Shadow Positions:")
    positions = cursor.execute("SELECT * FROM shadow_positions WHERE quantity > 0").fetchall()
    if not positions:
        print("  No active positions (FLAT).")
    for p in positions:
        print(f"  {p['symbol']}: {p['side']} {p['quantity']} @ {p['entry_price']}, entry_time: {p['entry_time']}")

    # 3. Check recent orders and events in the past 1 hour
    print("\nRecent Orders (Past 10):")
    orders = cursor.execute("SELECT ts, symbol, direction, quantity, filled_price, status FROM orders ORDER BY ts DESC LIMIT 10").fetchall()
    for o in orders:
        print(f"  {o['ts']} | {o['symbol']} | {o['direction']} | Qty: {o['quantity']} | Fill: {o['filled_price']} | Status: {o['status']}")

    conn.close()

if __name__ == '__main__':
    main()
