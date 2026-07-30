import sqlite3, os, json
import pandas as pd
from datetime import datetime

def main():
    print("=" * 85)
    print("      COMPREHENSIVE LIVE SYSTEM INSPECTION REPORT (JULY 24)      ")
    print("=" * 85)
    print(f"Server Time (BJ): {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'quant/trading/trading_log.db'
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # 1. Active Positions
    print("\n--- 1. ACTIVE POSITIONS (Current Real-Time) ---")
    positions = cur.execute("SELECT * FROM shadow_positions WHERE quantity > 0").fetchall()
    if positions:
        for p in positions:
            print(f"  [{p['symbol']}] Side: {p['side'].upper()} | Qty: {p['quantity']} | Entry Price: ${p['entry_price']} | Entry Time: {p['entry_time']}")
    else:
        print("  No active open positions (All FLAT).")

    # 2. Today's Closed Trades (July 24 & July 23)
    print("\n--- 2. RECENT CLOSED TRADES (Last 10) ---")
    trades = cur.execute("SELECT rowid, * FROM trades ORDER BY rowid DESC LIMIT 10").fetchall()
    if trades:
        for t in trades:
            dir_str = "LONG" if str(t['direction']) in ['1', 'LONG'] else "SHORT"
            t_time = t['exit_time'] if 'exit_time' in t.keys() and t['exit_time'] else (t['ts'] if 'ts' in t.keys() else 'N/A')
            pnl_pct_val = (t['pnl_pct'] * 100) if t['pnl_pct'] is not None else 0.0
            pnl_val = t['pnl'] if t['pnl'] is not None else 0.0
            print(f"  [{t_time}] {t['symbol']:<5} {dir_str:<5} | Entry: ${t['entry_price']} -> Exit: ${t['exit_price']} | PnL: {pnl_pct_val:+.2f}% (${pnl_val:+.2f}) | Type: {t['exit_type']}")
    else:
        print("  No closed trades found.")

    # 3. Processed Signals
    print("\n--- 3. RECENT PROCESSED SIGNALS ---")
    sigs = cur.execute("SELECT rowid, * FROM processed_signals ORDER BY rowid DESC LIMIT 10").fetchall()
    if sigs:
        for s in sigs:
            print(f"  [{s['signal_period']}] Symbol: {s['symbol']:<5} | Direction: {s['direction']:<5} | Factor Value: {s['factor_value']:+.6f}")
    else:
        print("  No processed signals.")

    # 4. Today's Key Events (Excluding Capital Updates)
    print("\n--- 4. TODAY'S KEY SYSTEM EVENTS (Excluding Capital Pulse) ---")
    events = cur.execute("SELECT id, timestamp, event_type, symbol, data FROM event_log WHERE event_type != 'capital_updated' ORDER BY id DESC LIMIT 10").fetchall()
    if events:
        for ev in events:
            print(f"  [{ev['timestamp']}] {ev['event_type']} | {ev['symbol']} | Detail: {ev['data']}")

    # 5. Capital
    print("\n--- 5. CAPITAL SUMMARY ---")
    row_cap = cur.execute("SELECT value FROM shadow_state WHERE key='capital'").fetchone()
    cap_val = row_cap[0] if row_cap else 'N/A'
    print(f"  Current Wallet Capital: ${cap_val}")

    conn.close()

if __name__ == '__main__':
    main()
