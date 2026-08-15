import sqlite3
conn = sqlite3.connect(r'd:\XNLH\quant\data\trading_log.db')
rows = conn.execute("SELECT action, COUNT(*), ROUND(AVG(confidence),3), MIN(created_at), MAX(created_at) FROM llm_decisions GROUP BY action").fetchall()
print('all-time action distribution:')
for r in rows:
    print(f'  {r[0]:14s} n={r[1]:3d} avg_conf={r[2]} | {r[3]} ~ {r[4]}')

print('\nlatest 10 records:')
for r in conn.execute("SELECT id, ts, symbol, action, confidence FROM llm_decisions ORDER BY id DESC LIMIT 10").fetchall():
    print(f'  id={r[0]} {r[1]} {r[2]:5s} {r[3]:14s} conf={r[4]}')
conn.close()
