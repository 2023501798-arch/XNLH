import sqlite3
import pandas as pd

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
df = pd.read_sql("SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='ZEC' AND ts LIKE '2026-07-20%' ORDER BY ts", conn)
print(df.to_string())
conn.close()
