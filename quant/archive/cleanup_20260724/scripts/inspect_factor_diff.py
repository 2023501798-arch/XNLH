import sqlite3

conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
cursor = conn.cursor()

print("--- processed_signals entries ---")
rows = cursor.execute("SELECT symbol, signal_period, direction, factor_value, created_at FROM processed_signals").fetchall()
for r in rows:
    print(r)

conn.close()
