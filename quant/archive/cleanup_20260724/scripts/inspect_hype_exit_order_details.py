import sqlite3, os

def main():
    print("=" * 65)
    print("      HYPE EXIT ORDER & SLIPPAGE DETAILS INSPECTION      ")
    print("=" * 65)

    db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Query event_log for position_closed event
    events = cursor.execute("SELECT timestamp, event_type, data FROM event_log WHERE symbol='HYPE' ORDER BY timestamp DESC LIMIT 10").fetchall()
    print("Recent Event Log entries for HYPE:")
    for e in events:
        print(f"  {e['timestamp']} | {e['event_type']} | {e['data']}")

    conn.close()

if __name__ == '__main__':
    main()
