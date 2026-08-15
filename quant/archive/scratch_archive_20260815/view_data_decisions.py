import sqlite3, pandas as pd

conn = sqlite3.connect('d:/XNLH/data/trading_log.db')
df = pd.read_sql("SELECT ts, symbol, action, confidence, latency_s, model_version, prompt_hash, substr(reasoning, 1, 80) as reasoning FROM llm_decisions ORDER BY id DESC LIMIT 5", conn)
print(df.to_string(index=False))
conn.close()
