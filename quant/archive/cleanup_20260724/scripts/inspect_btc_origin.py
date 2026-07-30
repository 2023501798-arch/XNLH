import sqlite3
import os

db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

print("--- Event Log for BTC ---")
events = cursor.execute("SELECT * FROM event_log WHERE symbol='BTC' ORDER BY created_at DESC LIMIT 15").fetchall()
for e in events:
    print(dict(e))

print("\n--- Orders Table for BTC ---")
orders = cursor.execute("SELECT * FROM orders WHERE symbol='BTC' ORDER BY ts DESC LIMIT 10").fetchall()
for o in orders:
    print(dict(o))

conn.close()
