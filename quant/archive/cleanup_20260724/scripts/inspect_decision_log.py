import sqlite3
import os

db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

print("--- RAW decision_log LIMIT 10 ---")
rows = cursor.execute("SELECT * FROM decision_log ORDER BY rowid DESC LIMIT 10").fetchall()
for r in rows:
    print(dict(r))

conn.close()
