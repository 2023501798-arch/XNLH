import sqlite3, pandas as pd

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
df_eth = pd.read_sql("SELECT ts, oi, oi_value FROM open_interest WHERE symbol='ETH' AND ts >= '2026-07-12' AND ts <= '2026-08-03' ORDER BY ts ASC", conn)
print("ETH rows between 07-12 and 08-03 in alpha_os.db:", len(df_eth))
print("Sample rows:")
print(df_eth.head(5))
print(df_eth.tail(5))
print("Min oi_value:", df_eth['oi_value'].min(), "Max oi_value:", df_eth['oi_value'].max())
conn.close()
