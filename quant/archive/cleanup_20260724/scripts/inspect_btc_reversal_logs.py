import sqlite3
import os

db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

print("--- Trades table around UTC 00:00 for BTC ---")
trades = cursor.execute("SELECT rowid, * FROM trades WHERE symbol='BTC' ORDER BY ts DESC LIMIT 10").fetchall()
for t in trades:
    print(dict(t))

print("\n--- Orders table around UTC 00:00 for BTC ---")
orders = cursor.execute("SELECT rowid, * FROM orders WHERE symbol='BTC' ORDER BY ts DESC LIMIT 10").fetchall()
for o in orders:
    print(dict(o))

conn.close()
