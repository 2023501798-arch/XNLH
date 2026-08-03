import sqlite3

conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
cursor = conn.cursor()

# 删除误判的熔断锁存与连亏数据
cursor.execute("DELETE FROM shadow_state WHERE key IN ('kill_switch_stopped', 'kill_switch_reason', 'consecutive_losses', 'stopped_at')")
conn.commit()
conn.close()

print("熔断锁存数据已重置！")
