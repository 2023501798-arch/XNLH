import sqlite3
import os

db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

print("--- Fixing HYPE entry_time in shadow_positions and trades ---")
# Find original position_opened timestamp for active HYPE
row = cursor.execute(
    "SELECT timestamp FROM event_log WHERE symbol='HYPE' AND event_type='position_opened' ORDER BY timestamp DESC LIMIT 1"
).fetchone()

if row and row[0]:
    real_ts = row[0]
    print(f"Found real position_opened timestamp for HYPE: {real_ts}")
    cursor.execute("UPDATE shadow_positions SET entry_time=? WHERE symbol='HYPE'", (real_ts,))
    print("Updated shadow_positions row count:", cursor.rowcount)
    cursor.execute("UPDATE trades SET entry_time=? WHERE symbol='HYPE' AND exit_price IS NULL", (real_ts,))
    print("Updated trades row count:", cursor.rowcount)

conn.commit()
conn.close()
print("Fix complete.")
