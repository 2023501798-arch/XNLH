import sqlite3
import os

db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

print("--- shadow_positions table ---")
rows = cursor.execute("SELECT * FROM shadow_positions").fetchall()
for r in rows:
    print(dict(r))

conn.close()
