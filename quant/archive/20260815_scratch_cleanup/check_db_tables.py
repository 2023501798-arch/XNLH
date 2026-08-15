import sqlite3, glob

for db in glob.glob('d:/XNLH/data/*.db'):
    con = sqlite3.connect(db)
    cur = con.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = cur.fetchall()
    print(f'Database: {db}')
    for t in tables:
        cur.execute(f"SELECT count(*) FROM {t[0]}")
        cnt = cur.fetchone()[0]
        # Also check sample symbol or columns
        cur.execute(f"PRAGMA table_info({t[0]})")
        cols = [c[1] for c in cur.fetchall()]
        print(f'  Table: {t[0]} ({cnt} rows), Columns: {cols}')
    con.close()
