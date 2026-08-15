import sqlite3, pandas as pd

for path in ["d:/XNLH/quant/scratch/_fresh_data.db", "d:/XNLH/quant/scratch/_fresh_data2.db"]:
    print("="*80)
    print("=== DB:", path, "===")
    print("="*80)
    try:
        conn = sqlite3.connect(path)
        tables = [t[0] for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        print("Tables:", tables)
        for t in tables:
            print(f"\n--- Table: {t} ---")
            df = pd.read_sql(f"SELECT * FROM {t} LIMIT 3", conn)
            print("Columns:", list(df.columns))
            print(df.to_string())
            counts = pd.read_sql(f"SELECT symbol, count(*) as count, min(ts) as min_ts, max(ts) as max_ts FROM {t} GROUP BY symbol", conn)
            print(counts.to_string())
        conn.close()
    except Exception as e:
        print("Error:", e)
