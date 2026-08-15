import sqlite3, pandas as pd

# Inspect alpha_os.db vs binance_vision_2021_2025.db
conn_a = sqlite3.connect('d:/XNLH/data/alpha_os.db')
conn_v = sqlite3.connect('d:/XNLH/data/binance_vision_2021_2025.db')

print("=== ETH in alpha_os.db (2025-08-22 15:00 ~ 23:00) ===")
df_a = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='ETH' AND ts LIKE '2025-08-22%' ORDER BY ts ASC", conn_a)
print(df_a.to_string())

print("\n=== ETH in binance_vision_2021_2025.db (2025-08-22 15:00 ~ 23:00) ===")
df_v = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='ETH' AND ts LIKE '2025-08-22%' ORDER BY ts ASC", conn_v)
print(df_v.to_string())

print("\n=== Shift Test: Is alpha_os.db shifted by N hours compared to binance_vision? ===")
df_v_full = pd.read_sql("SELECT ts, close as close_v FROM ohlcv_1h WHERE symbol='ETH' AND ts >= '2025-08-20' AND ts <= '2025-08-25' ORDER BY ts ASC", conn_v)
df_a_full = pd.read_sql("SELECT ts, close as close_a FROM ohlcv_1h WHERE symbol='ETH' AND ts >= '2025-08-20' AND ts <= '2025-08-25' ORDER BY ts ASC", conn_a)

merged = df_a_full.merge(df_v_full, on='ts')
print("Direct match sample:")
print(merged.head(10).to_string())

conn_a.close()
conn_v.close()
