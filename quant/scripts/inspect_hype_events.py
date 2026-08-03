import sqlite3
import pandas as pd

conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
df = pd.read_sql_query("SELECT created_at, event_type, trade_id, symbol, data FROM event_log WHERE symbol='HYPE' AND (created_at LIKE '%2026-07-31%' OR created_at LIKE '%2026-08-01%') ORDER BY created_at ASC", conn)
conn.close()

print(df.to_string())
