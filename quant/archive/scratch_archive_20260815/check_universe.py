import sqlite3

for db in ['d:/XNLH/data/semiconductor_data.db', 'd:/XNLH/data/alpha_os.db']:
    print('=' * 20, db.split('/')[-1])
    conn = sqlite3.connect(db)
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    print('tables:', tables)
    for t in tables:
        try:
            cols = [c[1] for c in conn.execute(f'PRAGMA table_info({t})').fetchall()]
            n = conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
            if 'symbol' in cols and 'ts' in cols:
                syms = [r[0] for r in conn.execute(f'SELECT DISTINCT symbol FROM {t}').fetchall()]
                rng = conn.execute(f'SELECT MIN(ts), MAX(ts) FROM {t}').fetchone()
                print(f'  {t}: n={n} syms={syms} range={rng[0]} ~ {rng[1]}')
            else:
                print(f'  {t}: n={n} cols={cols[:8]}')
        except Exception as e:
            print(f'  {t}: err {e}')
    conn.close()
