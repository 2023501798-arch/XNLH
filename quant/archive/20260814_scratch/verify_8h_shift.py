import sqlite3, pandas as pd

conn_a = sqlite3.connect('d:/XNLH/data/alpha_os.db')
conn_v = sqlite3.connect('d:/XNLH/data/binance_vision_2021_2025.db')

df_a = pd.read_sql("SELECT ts, close as close_a FROM ohlcv_1h WHERE symbol='ETH' AND ts >= '2025-08-01' AND ts <= '2025-08-31' ORDER BY ts ASC", conn_a)
df_v = pd.read_sql("SELECT ts, close as close_v FROM ohlcv_1h WHERE symbol='ETH' AND ts >= '2025-08-01' AND ts <= '2025-08-31' ORDER BY ts ASC", conn_v)

df_a['ts_dt'] = pd.to_datetime(df_a['ts'])
df_v['ts_dt'] = pd.to_datetime(df_v['ts'])

# Test shifting df_a by -8 hours
df_a['ts_shifted_minus_8h'] = df_a['ts_dt'] - pd.Timedelta(hours=8)

merged_shifted = df_a.merge(df_v, left_on='ts_shifted_minus_8h', right_on='ts_dt')
merged_shifted['diff'] = (merged_shifted['close_a'] - merged_shifted['close_v']).abs()
merged_shifted['pct_diff'] = merged_shifted['diff'] / merged_shifted['close_v'] * 100

print(f"Total compared rows with -8h shift: {len(merged_shifted)}")
print(f"Max percentage difference with -8h shift: {merged_shifted['pct_diff'].max():.6f}%")
print(f"Mean percentage difference with -8h shift: {merged_shifted['pct_diff'].mean():.6f}%")
print(f"Rows with diff < 0.01%: {(merged_shifted['pct_diff'] < 0.01).sum()} / {len(merged_shifted)}")

print("\nSample 10 rows after shifting alpha_os by -8h:")
print(merged_shifted[['ts_x', 'ts_shifted_minus_8h', 'close_a', 'close_v', 'pct_diff']].head(10).to_string())

conn_a.close()
conn_v.close()
