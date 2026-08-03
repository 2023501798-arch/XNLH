import sqlite3

conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
cursor = conn.cursor()

# 强行重置为标准的 0
cursor.execute("UPDATE shadow_state SET value='0' WHERE key='kill_switch_stopped'")
cursor.execute("UPDATE shadow_state SET value='0' WHERE key='consecutive_losses'")
cursor.execute("DELETE FROM shadow_state WHERE key='kill_switch_reason'")
cursor.execute("DELETE FROM shadow_state WHERE key='stopped_at'")

conn.commit()

# 查看 shadow_state 当前全量行
rows = cursor.execute("SELECT * FROM shadow_state").fetchall()
print("=== shadow_state 强行清理后的全量状态 ===")
for r in rows:
    print(f"  {r[0]:<25}: {r[1]}")

conn.close()
