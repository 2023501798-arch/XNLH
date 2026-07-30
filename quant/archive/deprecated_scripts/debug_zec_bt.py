import sqlite3
import pandas as pd
import numpy as np

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

oi = pd.read_sql("SELECT ts, oi_value FROM open_interest WHERE symbol='ZEC' ORDER BY ts", conn)
price = pd.read_sql("SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='ZEC' ORDER BY ts", conn)
conn.close()

oi['ts'] = pd.to_datetime(oi['ts'])
price['ts'] = pd.to_datetime(price['ts'])
merged = oi.set_index('ts').join(price.set_index('ts'), how='inner').dropna()
merged_6h = merged.resample('6h').agg({'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'}).dropna()
merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)

factor = merged_6h['factor'].dropna()

print("=== ZEC 6H Data for July 25 ~ 27 (UTC) ===")
LOOKBACK = 24
THRESHOLD = 20

for i in range(len(factor)-10, len(factor)):
    dt = factor.index[i]
    val = factor.iloc[i]
    win = factor.iloc[i-LOOKBACK:i]
    p_high = np.percentile(win, 80)
    p_low = np.percentile(win, 20)
    sig = 'LONG' if val >= p_high else ('SHORT' if val <= p_low else 'FLAT')
    print(f"UTC: {dt} | CST: {dt+pd.Timedelta(hours=8)} | Factor: {val:+.6f} | 80%: {p_high:+.6f} | 20%: {p_low:+.6f} | Sig: {sig}")
