import sqlite3, os
import ccxt

def main():
    print("=" * 65)
    print("      NIGHT LIVE STATUS & RECENT TRADES      ")
    print("=" * 65)

    db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # 1. Active positions
    pos = cursor.execute("SELECT * FROM shadow_positions WHERE quantity > 0").fetchall()
    print("Active Positions Right Now:")
    if not pos:
        print("  None (FLAT)")
    for p in pos:
        print(f"  {p['symbol']}: {p['side']} {p['quantity']} @ {p['entry_price']}, entry_time: {p['entry_time']}")

    # 2. Live prices from Binance
    try:
        exchange = ccxt.binance({
            'enableRateLimit': True,
            'options': {'defaultType': 'future'},
            'timeout': 5000,
        })
        tickers = exchange.fetch_tickers(['BTC/USDT:USDT', 'HYPE/USDT:USDT', 'ZEC/USDT:USDT'])
        print("\nLive Tickers:")
        for s_full, t in tickers.items():
            sym = s_full.split('/')[0]
            print(f"  {sym:5s}: Last = {t['last']}, 24h Change = {t.get('percentage', 0):.2f}%")
    except Exception as e:
        print(f"Error fetching live prices: {e}")

    # 3. Recent Trades in DB
    trades = cursor.execute("SELECT ts, symbol, direction, entry_price, exit_price, exit_type, pnl, pnl_pct FROM trades ORDER BY ts DESC LIMIT 5").fetchall()
    print("\nRecent Executed Trades (Past 5):")
    for t in trades:
        pnl_val = t['pnl'] if t['pnl'] is not None else 0.0
        pnl_pct = t['pnl_pct'] if t['pnl_pct'] is not None else 0.0
        exit_p = t['exit_price'] if t['exit_price'] is not None else 0.0
        print(f"  {t['ts']} | {t['symbol']} {t['direction']} | Entry: {t['entry_price']} -> Exit: {exit_p} | Type: {t['exit_type']} | PnL: ${pnl_val:+.2f} ({pnl_pct:+.2f}%)")

    conn.close()

if __name__ == '__main__':
    main()
