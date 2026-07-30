import sqlite3
import pandas as pd
import numpy as np

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
cols = [r[1] for r in conn.execute("PRAGMA table_info(open_interest)").fetchall()]
oi_col = 'open_interest_value'
for candidate in ['sum_open_interest_value', 'open_interest_value', 'oi_value', 'value']:
    if candidate in cols:
        oi_col = candidate
        break

df_oi = pd.read_sql_query(f"SELECT ts, symbol, {oi_col} as oi_value FROM open_interest WHERE symbol='BTC' ORDER BY ts DESC LIMIT 100", conn)
conn.close()

df_oi['ts'] = pd.to_datetime(df_oi['ts'])
df_oi.set_index('ts', inplace=True)
df_oi.sort_index(inplace=True)

oi_6h = df_oi.resample('6h', label='left', closed='left').last()
oi_6h['pct'] = oi_6h['oi_value'].pct_change(1)

print("--- BTC 6H Resampled OI in alpha_os.db ---")
print(oi_6h.tail(10))
