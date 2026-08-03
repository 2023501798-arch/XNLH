import sqlite3

conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
cursor = conn.cursor()

rows = cursor.execute("SELECT rowid, trade_id, symbol, direction, entry_price, exit_price, exit_time, signal_period FROM trades WHERE exit_price IS NULL OR exit_time IS NULL").fetchall()

print("=== 未闭合/exit为NULL的 trades 行 ===")
if not rows:
    print("  (没有任何未闭合的 trades 行)")
for r in rows:
    print(r)

conn.close()
