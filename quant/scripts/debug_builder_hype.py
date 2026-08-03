import sqlite3
import pandas as pd

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
df_k = pd.read_sql_query("SELECT * FROM ohlcv_1h WHERE symbol='HYPE' AND ts >= datetime('now', '-10 days')", conn)
df_oi = pd.read_sql_query("SELECT * FROM open_interest WHERE symbol='HYPE' AND ts >= datetime('now', '-10 days')", conn)
conn.close()

df_k['ts'] = pd.to_datetime(df_k['ts'], format='mixed', utc=True)
df_oi['ts'] = pd.to_datetime(df_oi['ts'], format='mixed', utc=True)

df_k = df_k.set_index('ts').sort_index()
df_oi = df_oi.set_index('ts').sort_index()

k6 = df_k.resample('6h').last().dropna(subset=['close'])
o6 = df_oi.resample('6h').last().dropna(subset=['oi_value'])

print("=== k6 的最后 5 行 ===")
print(k6.tail(5)[['symbol', 'close']])

print("\n=== o6 的最后 5 行 ===")
print(o6.tail(5)[['symbol', 'oi_value']])

d6 = o6.join(k6[['close']], how='inner')
print("\n=== d6 (join后) 的最后 5 行 ===")
print(d6.tail(5))
