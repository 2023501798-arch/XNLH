import sqlite3, pandas as pd

conn_a = sqlite3.connect('d:/XNLH/data/alpha_os.db')
conn_v = sqlite3.connect('d:/XNLH/data/binance_vision_2021_2025.db')

df_oi_a = pd.read_sql("SELECT ts, oi_value as oiv_a FROM open_interest WHERE symbol='ETH' AND ts >= '2025-08-01' AND ts <= '2025-08-31' ORDER BY ts ASC", conn_a)
df_oi_v = pd.read_sql("SELECT ts, oi_value as oiv_v FROM open_interest WHERE symbol='ETH' AND ts >= '2025-08-01' AND ts <= '2025-08-31' ORDER BY ts ASC", conn_v)

df_oi_a['ts_dt'] = pd.to_datetime(df_oi_a['ts'])
df_oi_v['ts_dt'] = pd.to_datetime(df_oi_v['ts'])

# 1. Direct match (0h shift)
merged_0h = df_oi_a.merge(df_oi_v, left_on='ts_dt', right_on='ts_dt')
merged_0h['diff_pct'] = (merged_0h['oiv_a'] - merged_0h['oiv_v']).abs() / merged_0h['oiv_v'] * 100
print(f"Direct match (0h shift) mean diff: {merged_0h['diff_pct'].mean():.4f}%")

# 2. -8h shift match
df_oi_a['ts_minus_8h'] = df_oi_a['ts_dt'] - pd.Timedelta(hours=8)
merged_8h = df_oi_a.merge(df_oi_v, left_on='ts_minus_8h', right_on='ts_dt')
merged_8h['diff_pct'] = (merged_8h['oiv_a'] - merged_8h['oiv_v']).abs() / merged_8h['oiv_v'] * 100
print(f"-8h shift match mean diff: {merged_8h['diff_pct'].mean():.4f}%")

conn_a.close()
conn_v.close()
