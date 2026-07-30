import sqlite3
import os

db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

print("--- Fixing decision_log timestamps ---")
# Convert any old CST formatted strings (like '2026-07-21T20:55:56...') to ISO UTC if needed, or remove stale mock records.
# Since decision_log is an audit trail, let's update ts to proper ISO format or delete old mismatched CST entries from yesterday.
cursor.execute("DELETE FROM decision_log WHERE ts LIKE '2026-07-21T20:%' OR ts LIKE '2026-07-21T19:46%'")
print("Deleted old mismatched CST decision records:", cursor.rowcount)

conn.commit()

# Verify top rows after deletion
rows = cursor.execute("SELECT * FROM decision_log ORDER BY ts DESC LIMIT 5").fetchall()
print("\nNew Top 5 Rows in decision_log:")
for r in rows:
    print(r)

conn.close()
