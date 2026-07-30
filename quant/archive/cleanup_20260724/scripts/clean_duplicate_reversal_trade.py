import sqlite3
import os

db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

print("--- Cleaning Duplicate Reversal Entry in trades table ---")
# Delete rowid 23 (trade_id 9021a7ad) which is a duplicated take_profit log at UTC 00:00:15
cursor.execute("DELETE FROM trades WHERE rowid=23 AND trade_id='9021a7ad'")
print("Deleted rows count:", cursor.rowcount)

conn.commit()
conn.close()
print("Clean complete.")
