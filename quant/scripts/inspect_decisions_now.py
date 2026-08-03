import sqlite3

conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
conn.row_factory = sqlite3.Row
rows = conn.execute("SELECT * FROM decision_log ORDER BY rowid DESC LIMIT 10").fetchall()
print("=== 最近 10 条 decision_log 决策日志 ===")
for r in rows:
    print(dict(r))

intents = conn.execute("SELECT * FROM intents ORDER BY rowid DESC LIMIT 10").fetchall()
print("\n=== 最近 10 条 intents 交易意图日志 ===")
for i in intents:
    print(dict(i))

conn.close()
