import sqlite3, pandas as pd

for path in ["d:/XNLH/data/trading_log.db", "d:/XNLH/quant/data/trading_log.db"]:
    print("="*80)
    print("=== DB:", path, "===")
    print("="*80)
    try:
        conn = sqlite3.connect(path)
        tables = [t[0] for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        print("Tables:", tables)
        if "trades" in tables:
            df = pd.read_sql("SELECT * FROM trades ORDER BY exit_time DESC LIMIT 20", conn)
            print("\n[TRADES]:")
            print(df.to_string())
        conn.close()
    except Exception as e:
        print("Error:", e)
