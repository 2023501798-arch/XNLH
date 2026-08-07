import sqlite3
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
rows = conn.execute('SELECT symbol, state, activity, ic_7d FROM regime_gate_state').fetchall()
for r in rows:
    print(f'  {r[0]}: state={r[1]} activity={r[2]} ic_7d={r[3]}')
conn.close()
