"""检查实盘交易记录"""
import sqlite3

DB_PATH = '/opt/xnlh/data/trading_log.db'

conn = sqlite3.connect(DB_PATH)

# 检查trades表结构
print("=== trades table structure ===")
cols = conn.execute("PRAGMA table_info(trades)").fetchall()
for c in cols:
    print(f"  {c[1]}: {c[2]}")

# 检查最近交易
print("\n=== Recent trades ===")
rows = conn.execute("SELECT * FROM trades ORDER BY rowid DESC LIMIT 5").fetchall()
col_names = [c[1] for c in cols]
print(f"Columns: {col_names}")
for r in rows:
    print(f"  {dict(zip(col_names, r))}")

# 检查shadow_positions
print("\n=== shadow_positions ===")
rows = conn.execute("SELECT * FROM shadow_positions").fetchall()
cols = conn.execute("PRAGMA table_info(shadow_positions)").fetchall()
col_names = [c[1] for c in cols]
for r in rows:
    print(f"  {dict(zip(col_names, r))}")

# 检查signals最新
print("\n=== Latest signals ===")
rows = conn.execute("SELECT * FROM signals ORDER BY rowid DESC LIMIT 10").fetchall()
cols = conn.execute("PRAGMA table_info(signals)").fetchall()
col_names = [c[1] for c in cols]
for r in rows:
    print(f"  {dict(zip(col_names, r))}")

# 检查orders
print("\n=== orders ===")
rows = conn.execute("SELECT * FROM orders ORDER BY rowid DESC LIMIT 5").fetchall()
cols = conn.execute("PRAGMA table_info(orders)").fetchall()
col_names = [c[1] for c in cols]
for r in rows:
    print(f"  {dict(zip(col_names, r))}")

# 检查trading.db（实盘交易数据库）
print("\n=== trading.db ===")
conn2 = sqlite3.connect('/opt/xnlh/data/trading.db')
tables = conn2.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
print(f"Tables: {[t[0] for t in tables]}")
for t in tables:
    name = t[0]
    count = conn2.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
    print(f"  {name}: {count} rows")
conn2.close()

conn.close()
