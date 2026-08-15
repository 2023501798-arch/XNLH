import sqlite3
conn = sqlite3.connect(r'd:\XNLH\data\trading_log.db')
try:
    rows = conn.execute("SELECT action, COUNT(*), ROUND(AVG(confidence),3) FROM llm_decisions GROUP BY action").fetchall()
    print('V2 benchmark action distribution:')
    total = 0
    for r in rows:
        print(f'  {r[0]:14s} n={r[1]:3d} avg_conf={r[2]}')
        total += r[1]
    print(f'  TOTAL: {total}')
    print('\nlatest 6:')
    for r in conn.execute("SELECT id, ts, symbol, action, confidence, substr(reasoning,1,70) FROM llm_decisions ORDER BY id DESC LIMIT 6").fetchall():
        print(f'  id={r[0]} {r[1][5:16]} {r[2]:5s} {r[3]:14s} conf={r[4]:.2f} | {r[5]}')
except Exception as e:
    print('ERR', e)
    print(conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall())
conn.close()
