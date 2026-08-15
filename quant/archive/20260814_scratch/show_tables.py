import sqlite3
conn = sqlite3.connect(r'd:\XNLH\data\alpha_os.db')
cur = conn.cursor()
cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = [r[0] for r in cur.fetchall()]
print("Tables:", tables)
for t in tables:
    cur.execute(f"PRAGMA table_info({t})")
    cols = [(r[1], r[2]) for r in cur.fetchall()]
    cur.execute(f"SELECT COUNT(*) FROM {t}")
    cnt = cur.fetchone()[0]
    print(f"\n{t} ({cnt} rows):")
    for c in cols:
        print(f"  {c[0]} {c[1]}")
conn.close()
