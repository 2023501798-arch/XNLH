import sqlite3, os
import pandas as pd

conn = sqlite3.connect('quant/data/full_july_data.db')
print("Symbols in ohlcv_1h:", pd.read_sql_query("SELECT DISTINCT symbol FROM ohlcv_1h", conn))
df_k = pd.read_sql_query("SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='HYPE' LIMIT 5", conn)
print("HYPE head:", df_k)
conn.close()
