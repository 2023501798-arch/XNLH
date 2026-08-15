import sqlite3, pandas as pd

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
for table in ['ohlcv_1h', 'open_interest', 'funding_rate']:
    df = pd.read_sql(f"SELECT symbol, count(*), min(ts), max(ts) FROM {table} GROUP BY symbol", conn)
    print(f"--- {table} ---")
    print(df)
conn.close()
