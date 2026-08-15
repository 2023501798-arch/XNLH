import sqlite3

for db_name in ['semiconductor_5m_data.db', 'semiconductor_data.db', 'us_stocks.db']:
    path = rf'd:\XNLH\data\{db_name}'
    print('=' * 70)
    print(db_name)
    conn = sqlite3.connect(path)
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    print('tables:', tables)
    for t in tables:
        cols = [c[1] for c in conn.execute(f'PRAGMA table_info({t})').fetchall()]
        n = conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
        print(f'  {t}: {n} rows, cols={cols}')
        if 'symbol' in cols and 'ts' in cols:
            for row in conn.execute(f"""
                SELECT symbol, MIN(ts), MAX(ts), COUNT(*) FROM {t} GROUP BY symbol
            """).fetchall():
                print('   ', row)
    conn.close()
