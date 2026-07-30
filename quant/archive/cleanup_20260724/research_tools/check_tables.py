"""检查trading_log.db表结构"""
import sqlite3

DB_PATH = '/opt/xnlh/data/trading_log.db'

conn = sqlite3.connect(DB_PATH)
tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
print("Tables:", [t[0] for t in tables])
for t in tables:
    name = t[0]
    count = conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
    cols = [c[1] for c in conn.execute(f"PRAGMA table_info({name})").fetchall()]
    print(f"  {name}: {count} rows, columns: {cols[:8]}")

# 检查实盘交易记录
print("\n--- Recent trades ---")
try:
    rows = conn.execute("SELECT * FROM trades ORDER BY id DESC LIMIT 5").fetchall()
    cols = [c[1] for c in conn.execute("PRAGMA table_info(trades)").fetchall()]
    print(f"Columns: {cols}")
    for r in rows:
        print(f"  {r}")
except Exception as e:
    print(f"Error: {e}")

conn.close()
