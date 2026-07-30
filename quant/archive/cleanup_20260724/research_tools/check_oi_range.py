"""检查OI数据的时间范围"""
import sqlite3
import pandas as pd

conn = sqlite3.connect('D:/XNLH/data/alpha_os.db')
oi = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

print(f'Total rows: {len(oi)}')
print(f'\nBy symbol:')
for symbol in oi['symbol'].unique():
    subset = oi[oi['symbol'] == symbol]
    print(f'  {symbol}: {len(subset)} rows')

print(f'\nTime range: {oi["ts"].min()} to {oi["ts"].max()}')
