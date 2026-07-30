import sqlite3
import os

db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

print("--- Trades Table in trading_log.db ---")
trades = cursor.execute("SELECT rowid, * FROM trades ORDER BY ts DESC LIMIT 10").fetchall()
for t in trades:
    print(dict(t))

conn.close()
