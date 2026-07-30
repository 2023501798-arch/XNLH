import sqlite3
import pandas as pd
import numpy as np

DB_OI = 'data/alpha_os.db'

conn = sqlite3.connect(DB_OI)
oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol="BTC" ORDER BY ts', conn)
conn.close()

oi['ts'] = pd.to_datetime(oi['ts'])
oi = oi.set_index('ts')

# Method A: Backtest method
oi_6h_bt = oi.resample('6h').agg({'oi_value': 'last'}).dropna()
factor_bt = oi_6h_bt['oi_value'].pct_change(1).dropna()

# Method B: AlphaEngine method
oi_6h_engine = oi.resample('6h').last().dropna()
factor_engine = oi_6h_engine['oi_value'].pct_change(1).dropna()

diff = (factor_bt - factor_engine).abs().max()
print(f"Max Difference: {diff}")
if diff == 0.0:
    print("MATCH 100%: Mathematical Identity Confirmed.")
