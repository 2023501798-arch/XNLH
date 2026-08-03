import sqlite3
import pandas as pd

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
df = pd.read_sql_query("SELECT ts, symbol, open, high, low, close FROM ohlcv_binance WHERE symbol='HYPE' AND ts LIKE '%2026-07-31%' ORDER BY ts ASC", conn)
conn.close()

print(df.to_string())
