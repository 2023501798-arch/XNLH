import sqlite3, pandas as pd

conn_fresh = sqlite3.connect('d:/XNLH/quant/scratch/_fresh_data2.db')
df_btc = pd.read_sql("SELECT min(ts), max(ts), count(*) FROM ohlcv_1h WHERE symbol='BTC'", conn_fresh)
df_eth = pd.read_sql("SELECT min(ts), max(ts), count(*) FROM ohlcv_1h WHERE symbol='ETH'", conn_fresh)
print("BTC in _fresh_data2.db:", df_btc.to_dict('records'))
print("ETH in _fresh_data2.db:", df_eth.to_dict('records'))
conn_fresh.close()

conn_semi = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df_semi = pd.read_sql("SELECT symbol, min(ts), max(ts), count(*) FROM ohlcv_1h GROUP BY symbol", conn_semi)
print("\nSemiconductor Data DB:\n", df_semi.to_string())
conn_semi.close()
