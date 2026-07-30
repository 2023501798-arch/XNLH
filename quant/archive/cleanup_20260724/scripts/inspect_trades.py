import sqlite3
import os
import pprint

def main():
    db_path = '/opt/xnlh/data/trading_log.db'
    if not os.path.exists(db_path):
        db_path = 'data/trading_log.db'
        
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    print("--- Trades Table ---")
    trades = cursor.execute("SELECT * FROM trades ORDER BY ts DESC LIMIT 10").fetchall()
    for t in trades:
        print(dict(t))
        
    print("\n--- Event Log (Last 10 position/order events) ---")
    events = cursor.execute(
        "SELECT * FROM event_log WHERE event_type IN ('position_opened', 'position_closed', 'order_filled') ORDER BY created_at DESC LIMIT 10"
    ).fetchall()
    for e in events:
        print(dict(e))
        
    conn.close()

if __name__ == '__main__':
    main()
