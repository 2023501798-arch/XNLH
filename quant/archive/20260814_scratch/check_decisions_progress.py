import sqlite3, pandas as pd

for db in ['d:/XNLH/data/trading_log.db', 'd:/XNLH/quant/data/trading_log.db']:
    try:
        conn = sqlite3.connect(db)
        df = pd.read_sql("SELECT id, ts, symbol, action, confidence, market_regime FROM llm_decisions ORDER BY id DESC LIMIT 10", conn)
        print(f"DB: {db} (Count={len(df)})")
        print(df.to_string())
        conn.close()
    except Exception as e:
        print(f"Error {db}: {e}")
