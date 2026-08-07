import sqlite3
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')

# Check schema first
cols = conn.execute("PRAGMA table_info(trades)").fetchall()
col_names = [c[1] for c in cols]
print(f"Trades columns: {col_names}")

# Check for open positions
rows = conn.execute("SELECT * FROM trades ORDER BY rowid DESC LIMIT 5").fetchall()
print("\nLast 5 trades:")
for r in rows:
    print(f"  {r}")

# Check shadow_state for positions
try:
    state = conn.execute("SELECT * FROM shadow_state WHERE key LIKE '%position%' OR key LIKE '%hold%' OR key LIKE '%open%'").fetchall()
    print(f"\nPosition state: {state}")
except:
    pass

# Check current equity
try:
    eq = conn.execute("SELECT * FROM equity ORDER BY ts DESC LIMIT 3").fetchall()
    print(f"\nLast 3 equity snapshots: {eq}")
except:
    pass

conn.close()
