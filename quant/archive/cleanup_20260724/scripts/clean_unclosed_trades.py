import sqlite3
import os

db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
print(f"Cleaning unclosed trade entries from {db_path}...")

conn = sqlite3.connect(db_path)
cursor = conn.cursor()

cursor.execute("DELETE FROM trades WHERE exit_price IS NULL")
print("Deleted unclosed rows count:", cursor.rowcount)

conn.commit()
conn.close()
print("Clean complete.")
