import sqlite3, os

def main():
    print("=" * 65)
    print("      REAL LIVE EXIT EVENT INSPECTION      ")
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
        print(f"  {p['symbol']}: {p['side']} {p['quantity']} @ {p['entry_price']}")

    # 2. Latest Trades in DB
    trades = cursor.execute("SELECT ts, symbol, direction, entry_price, exit_price, exit_type, pnl, pnl_pct FROM trades ORDER BY ts DESC LIMIT 3").fetchall()
    print("\nLatest Executed Trades:")
    for t in trades:
        pnl_val = t['pnl'] if t['pnl'] is not None else 0.0
        pnl_pct = t['pnl_pct'] if t['pnl_pct'] is not None else 0.0
        exit_p = t['exit_price'] if t['exit_price'] is not None else 0.0
        print(f"  {t['ts']} | {t['symbol']} {t['direction']} | Entry: {t['entry_price']} -> Exit: {exit_p} | Type: {t['exit_type']} | PnL: ${pnl_val:+.2f} ({pnl_pct:+.2f}%)")

    conn.close()

if __name__ == '__main__':
    main()
