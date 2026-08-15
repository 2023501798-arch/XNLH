"""
Inspect why local OI differs from Binance official metrics
"""
import requests
import io
import zipfile
import csv
import sqlite3
import pandas as pd

BASE = 'https://data.binance.vision'
sym_bn = 'BTCUSDT'
d_str = '2024-08-05'

url = f"{BASE}/data/futures/um/daily/metrics/{sym_bn}/{sym_bn}-metrics-{d_str}.zip"
r = requests.get(url, timeout=10)
zf = zipfile.ZipFile(io.BytesIO(r.content))

with zf.open(zf.namelist()[0]) as f:
    df_metrics = pd.read_csv(f)

print("Official Metrics Columns:", df_metrics.columns.tolist())
print("\nOfficial Metrics First 15 rows:")
print(df_metrics[['create_time', 'symbol', 'sum_open_interest', 'sum_open_interest_value']].head(15))

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
local_oi = pd.read_sql(
    f"SELECT ts, symbol, oi, oi_value FROM open_interest WHERE symbol='BTC' AND ts LIKE '{d_str}%' ORDER BY ts",
    conn
)
conn.close()

print("\nLocal DB 2024-08-05 rows:")
print(local_oi.head(10))

# Compare the exact timestamps
print("\nLet's check what timestamp in official metrics matches local DB:")
for idx, loc_row in local_oi.head(5).iterrows():
    loc_ts = loc_row['ts']
    loc_val = loc_row['oi_value']
    # Find closest value in df_metrics
    df_metrics['diff'] = (df_metrics['sum_open_interest_value'] - loc_val).abs()
    best_match = df_metrics.sort_values('diff').iloc[0]
    print(f"Local TS: {loc_ts} (val={loc_val:,.0f})")
    print(f"  -> Best match in official metrics: {best_match['create_time']} (val={best_match['sum_open_interest_value']:,.0f}, diff={best_match['diff']:.0f})")
