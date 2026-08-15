import sqlite3, pandas as pd

print("=== Checking active positions in trading_log.db ===")
for db_path in ['d:/XNLH/data/trading_log.db', 'd:/XNLH/quant/data/trading_log.db']:
    try:
        conn = sqlite3.connect(db_path)
        tables = [t[0] for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        print(f"\nDB: {db_path} | Tables: {tables}")
        for t in tables:
            if 'position' in t.lower() or 'order' in t.lower() or 'trade' in t.lower() or 'state' in t.lower():
                df = pd.read_sql(f"SELECT * FROM {t} ORDER BY rowid DESC LIMIT 5", conn)
                print(f"--- Table: {t} ---")
                print(df.to_string())
        conn.close()
    except Exception as e:
        print(f"Error checking {db_path}: {e}")
