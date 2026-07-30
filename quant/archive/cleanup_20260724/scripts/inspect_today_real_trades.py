import sqlite3, os
import pandas as pd

def main():
    print("=" * 65)
    print("      TODAY REAL LIVE TRADES & EQUITY INSPECTION      ")
    print("=" * 65)

    db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # 1. Fetch Today Equity Curve
    today_start = '2026-07-22T00:00:00'
    equities = cursor.execute("SELECT ts, equity FROM equity WHERE ts >= ? ORDER BY ts ASC", (today_start,)).fetchall()
    if equities:
        start_eq = equities[0]['equity']
        end_eq = equities[-1]['equity']
        diff_eq = end_eq - start_eq
        print(f"Today Equity:")
        print(f"  Start (00:00 UTC) : ${start_eq:.2f} USDT")
        print(f"  Current           : ${end_eq:.2f} USDT")
        print(f"  Today Change      : {diff_eq:+.2f} USDT ({(diff_eq/start_eq)*100:+.2f}%)")

    # 2. Fetch Today Trades
    trades = cursor.execute("SELECT ts, symbol, direction, entry_price, exit_price, exit_type, pnl, pnl_pct FROM trades WHERE ts >= ? ORDER BY ts ASC", (today_start,)).fetchall()
    print(f"\nToday Executed Trades ({len(trades)} trades):")
    for t in trades:
        pnl_val = t['pnl'] if t['pnl'] is not None else 0.0
        pnl_pct = t['pnl_pct'] if t['pnl_pct'] is not None else 0.0
        exit_p = t['exit_price'] if t['exit_price'] is not None else 0.0
        print(f"  {t['ts']} | {t['symbol']} {t['direction']} | Entry: {t['entry_price']} -> Exit: {exit_p} | Type: {t['exit_type']} | PnL: ${pnl_val:+.2f} ({pnl_pct:+.2f}%)")

    # 3. Active Positions
    pos = cursor.execute("SELECT * FROM shadow_positions WHERE quantity > 0").fetchall()
    print(f"\nActive Position Right Now:")
    if not pos:
        print("  None (FLAT)")
    for p in pos:
        print(f"  {p['symbol']} {p['side']} {p['quantity']} @ {p['entry_price']}")

    conn.close()

if __name__ == '__main__':
    main()
