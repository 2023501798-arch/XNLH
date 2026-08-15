import sqlite3, pandas as pd

for db in ['d:/XNLH/data/trading_log.db', 'd:/XNLH/quant/data/trading_log.db']:
    try:
        conn = sqlite3.connect(db)
        df = pd.read_sql("SELECT count(*) FROM llm_decisions", conn)
        print(f"{db}: {df.iloc[0,0]} rows")
        conn.close()
    except Exception as e:
        print(f"Error {db}: {e}")
