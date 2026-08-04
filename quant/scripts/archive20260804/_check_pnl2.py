import sqlite3
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')

# Exit type breakdown (handle NULL pnl)
print("=== Exit type breakdown ===")
rows = conn.execute("""
    SELECT COALESCE(exit_type, 'NULL'), COUNT(*) as cnt, COALESCE(ROUND(SUM(pnl), 2), 0) as pnl
    FROM trades WHERE ts >= '2026-07-24'
    GROUP BY exit_type ORDER BY cnt DESC
""").fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]} trades, PnL={r[2]:+.2f}")

# Capital history
print("\n=== Capital history ===")
rows2 = conn.execute("""
    SELECT ts, equity FROM equity WHERE ts >= '2026-07-24' ORDER BY ts LIMIT 1
""").fetchone()
rows3 = conn.execute("""
    SELECT ts, equity FROM equity ORDER BY ts DESC LIMIT 1
""").fetchone()
if rows2:
    print(f"  Start equity ({rows2[0]}): {rows2[1]:.2f} USDT")
if rows3:
    print(f"  Current equity ({rows3[0]}): {rows3[1]:.2f} USDT")
if rows2 and rows3:
    print(f"  Total return: {(rows3[1]/rows2[1]-1)*100:+.2f}%")
    print(f"  Drawdown: {rows3[1] - rows2[1]:+.2f} USDT")

# Also check shadow_state for capital
rows4 = conn.execute("SELECT value FROM shadow_state WHERE key='capital'").fetchone()
if rows4:
    print(f"  shadow_state capital: {float(rows4[0]):.2f} USDT")

conn.close()
