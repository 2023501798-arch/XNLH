import sqlite3

db = sqlite3.connect(r'd:\XNLH\data\trading_log.db')
cur = db.cursor()
tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
print('tables:', tables)
for t in tables:
    n = cur.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
    cols = [c[1] for c in cur.execute(f'PRAGMA table_info({t})').fetchall()]
    print(f'{t}: rows={n} cols={cols}')
    for row in cur.execute(f'SELECT * FROM {t} ORDER BY rowid DESC LIMIT 5'):
        print('   ', row)
