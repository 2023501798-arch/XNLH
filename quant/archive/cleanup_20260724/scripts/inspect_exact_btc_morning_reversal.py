import sqlite3, os

def main():
    print("=" * 75)
    print("      EXACT REAL MORNING (08:00 / 00:00 UTC) BTC LOGS INSPECTION      ")
    print("=" * 75)

    db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    print("1. All Trades Recorded in DB for BTC:")
    trades = cursor.execute("SELECT * FROM trades WHERE symbol='BTC' ORDER BY ts ASC").fetchall()
    for t in trades:
        print(f"  {t['ts']} | Symbol: BTC | Direction: {t['direction']} | Entry: {t['entry_price']} -> Exit: {t['exit_price']} | ExitType: {t['exit_type']} | PnL: ${t['pnl']}")

    print("\n2. Position Events Recorded in event_log:")
    events = cursor.execute("SELECT * FROM event_log WHERE symbol='BTC' ORDER BY timestamp ASC").fetchall()
    for e in events[-10:]:
        print(f"  {e['timestamp']} | Event: {e['event_type']} | Data: {e['data']}")

    conn.close()

if __name__ == '__main__':
    main()
