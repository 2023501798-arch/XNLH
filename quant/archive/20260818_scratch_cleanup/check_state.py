import sqlite3
con = sqlite3.connect(r'd:/XNLH/data/trading_log.db')
rows = con.execute('SELECT key, value FROM shadow_state').fetchall()
print('shadow_state:', rows[:12])
rows2 = con.execute('SELECT symbol, side, quantity, entry_price FROM shadow_positions').fetchall()
print('positions:', rows2)
rows3 = con.execute('SELECT COUNT(*), MAX(created_at) FROM event_log').fetchone()
print('event_log:', rows3)
