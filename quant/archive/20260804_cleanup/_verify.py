import sqlite3
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')

print("=== Signals (last 20) ===")
rows = conn.execute("SELECT ts, symbol, direction, status, score FROM signals ORDER BY rowid DESC LIMIT 20").fetchall()
for r in rows:
    print(f"  {r[0][:19]}  {r[1]:5s}  {r[2]:5s}  {r[3] or 'SIGNAL':8s}  score={r[4]:.4f}")

print(f"\nTotal signals: {conn.execute('SELECT COUNT(*) FROM signals').fetchone()[0]}")

print("\n=== Decision Log (last 10) ===")
rows = conn.execute("SELECT ts, portfolio, risk, reason FROM decision_log ORDER BY rowid DESC LIMIT 10").fetchall()
for r in rows:
    print(f"  {r[0][:19]}  {r[1]:20s}  {r[2]:6s}  {r[3][:40] if r[3] else '--'}")

print(f"\nTotal decisions: {conn.execute('SELECT COUNT(*) FROM decision_log').fetchone()[0]}")

# Check signals from today specifically
print("\n=== Today's signals ===")
rows = conn.execute("SELECT ts, symbol, direction, status FROM signals WHERE ts LIKE '2026-08-03%' ORDER BY ts DESC").fetchall()
for r in rows:
    print(f"  {r[0][:19]}  {r[1]:5s}  {r[2]:5s}  {r[3] or 'SIGNAL'}")
print(f"Today total: {len(rows)}")

conn.close()
