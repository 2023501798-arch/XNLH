import sqlite3, sys
sys.stdout.reconfigure(encoding='utf-8')
for db in [r'd:/XNLH/data/us_stocks.db', r'd:/XNLH/data/semiconductor_data.db']:
    try:
        conn = sqlite3.connect(db)
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        print(f"=== {db} ===")
        for t in tables:
            try:
                row = conn.execute(f"SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM {t} GROUP BY symbol").fetchall()
                for r in row:
                    print(f"  {t}: {r[0]} -> {r[1]} bars | {r[2]} .. {r[3]}")
            except:
                pass
        conn.close()
    except Exception as e:
        print(f"{db}: {e}")
    print()
