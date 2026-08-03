import sqlite3
c = sqlite3.connect('/opt/xnlh/data/trading_log.db')
# BUG-4: last_signal_hour 改为 per-symbol key (last_signal_hour_{SYMBOL})
c.execute("DELETE FROM shadow_state WHERE key LIKE 'last_signal_hour_%'")
# 清理旧的全局 key (向后兼容)
c.execute("DELETE FROM shadow_state WHERE key='last_signal_hour'")
c.commit()
c.close()
print('CLEARED all last_signal_hour locks (per-symbol + legacy)')
