import sqlite3
import os
import pandas as pd
import numpy as np
from datetime import datetime, timezone

data_dir = os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data' if os.path.exists('/opt/xnlh/data') else 'data')
alpha_db = os.path.join(data_dir, 'alpha_os.db')

conn = sqlite3.connect(alpha_db)
symbol = 'BTC'
lookback = 24
threshold = 20

limit = (lookback + 48) * 6
oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT ?', conn, params=(symbol, limit))

oi['ts'] = pd.to_datetime(oi['ts'])
oi = oi.set_index('ts').sort_index()

oi_6h = oi.resample('6h').last().dropna()

now_utc = datetime.now(timezone.utc)
current_hour = now_utc.hour
current_6h = (current_hour // 6) * 6

raw_latest = oi_6h.index[-1]
if len(oi_6h) >= 2 and oi_6h.index[-1].hour == current_6h:
    oi_6h = oi_6h.iloc[:-1]

factor = oi_6h['oi_value'].pct_change(1).dropna()

latest_bar_ts = factor.index[-1]
current = factor.iloc[-1]
window = factor.iloc[-lookback-1:-1]

p_high = np.percentile(window, 100 - threshold)
p_low = np.percentile(window, threshold)
percentile = (window < current).mean()

print(f"=== BTC Signal Breakdown ===")
print(f"Current UTC Time: {now_utc.strftime('%Y-%m-%d %H:%M:%S')}")
print(f"Raw Resampled Latest Bar: {raw_latest}")
print(f"Used Completed 6H Bar TS: {latest_bar_ts}")
print(f"Current Factor Value (6H OI Chg): {current:.6f} ({current*100:.2f}%)")
print(f"Lookback Window Min/Max: {window.min():.6f} / {window.max():.6f}")
print(f"p_high (80th Percentile / LONG threshold): {p_high:.6f} ({p_high*100:.2f}%)")
print(f"p_low (20th Percentile / SHORT threshold): {p_low:.6f} ({p_low*100:.2f}%)")
print(f"Current Percentile Rank: {percentile*100:.1f}%")

if current >= p_high:
    print("Signal Decision: LONG (Factor >= p_high)")
elif current <= p_low:
    print("Signal Decision: SHORT (Factor <= p_low)")
else:
    print("Signal Decision: FLAT (Factor is within threshold window)")

conn.close()
