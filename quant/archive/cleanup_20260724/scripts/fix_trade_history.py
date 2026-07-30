import sqlite3
import os
import json

def main():
    db_path = '/opt/xnlh/data/trading_log.db'
    if not os.path.exists(db_path):
        db_path = 'data/trading_log.db'
        
    print(f"Connecting to database: {db_path}")
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # 1. Update the trades table entry for this BTC trade
    print("Updating trades table...")
    cursor.execute("""
        UPDATE trades 
        SET entry_price = 64332.8,
            exit_price = 64479.6,
            pnl = 0.1648,
            pnl_pct = 0.00228,
            fee_total = 0.1288,
            reason = 'FLAT signal (Reconstructed)'
        WHERE symbol = 'BTC' AND (ts LIKE '2026-07-20T01:04:%' OR exit_time LIKE '2026-07-20T01:04:%')
    """)
    print("Rows affected in trades:", cursor.rowcount)
    
    # 2. Update orders table
    print("Updating orders table...")
    # Entry order 1 (21:07:09 approx)
    cursor.execute("""
        UPDATE orders
        SET filled_price = 64337.5,
            fee = 0.03217,
            status = 'filled'
        WHERE symbol = 'BTC' AND direction = 'LONG' AND ts LIKE '2026-07-19T21:07:%'
    """)
    print("Rows affected in orders (Entry 1):", cursor.rowcount)
    
    # Entry order 2 (21:10:59 approx, manual test order)
    cursor.execute("""
        UPDATE orders
        SET filled_price = 64328.1,
            fee = 0.03216,
            status = 'filled'
        WHERE symbol = 'BTC' AND direction = 'LONG' AND ts LIKE '2026-07-19T21:10:%'
    """)
    print("Rows affected in orders (Entry 2):", cursor.rowcount)
    
    # Exit order (01:04:47 approx)
    cursor.execute("""
        UPDATE orders
        SET filled_price = 64479.6,
            fee = 0.06448,
            status = 'filled'
        WHERE symbol = 'BTC' AND direction = 'FLAT' AND ts LIKE '2026-07-20T01:04:%'
    """)
    print("Rows affected in orders (Exit):", cursor.rowcount)
    
    # 3. Update event_log table
    print("Updating event_log table...")
    # Select position_closed events around 01:04
    rows = cursor.execute("""
        SELECT id, data FROM event_log 
        WHERE symbol = 'BTC' AND event_type = 'position_closed' AND timestamp LIKE '2026-07-20T01:04:%'
    """).fetchall()
    
    for row in rows:
        evt_id = row[0]
        try:
            data = json.loads(row[1])
            data['exit_price'] = 64479.6
            data['pnl'] = 0.1648
            data['pnl_pct'] = 0.00228
            cursor.execute("UPDATE event_log SET data = ? WHERE id = ?", (json.dumps(data), evt_id))
            print(f"Updated event_log position_closed id {evt_id}")
        except Exception as e:
            print(f"Error updating event_log {evt_id}: {e}")
            
    # Select order_filled events around 01:04
    rows = cursor.execute("""
        SELECT id, data FROM event_log 
        WHERE symbol = 'BTC' AND event_type = 'order_filled' AND timestamp LIKE '2026-07-20T01:04:%'
    """).fetchall()
    
    for row in rows:
        evt_id = row[0]
        try:
            data = json.loads(row[1])
            data['filled_price'] = 64479.6
            data['fee'] = 0.06448
            cursor.execute("UPDATE event_log SET data = ? WHERE id = ?", (json.dumps(data), evt_id))
            print(f"Updated event_log order_filled id {evt_id}")
        except Exception as e:
            print(f"Error updating event_log {evt_id}: {e}")

    conn.commit()
    conn.close()
    print("Database updates committed successfully.")

if __name__ == '__main__':
    main()
