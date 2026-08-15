"""
Verify 5-Minute Metrics Aggregation from Binance Vision
"""
import requests, io, zipfile, csv
import pandas as pd
from datetime import datetime, timezone

url = "https://data.binance.vision/data/futures/um/daily/metrics/BTCUSDT/BTCUSDT-metrics-2024-01-15.zip"
r = requests.get(url, timeout=10)
zf = zipfile.ZipFile(io.BytesIO(r.content))

with zf.open(zf.namelist()[0]) as f:
    df_raw = pd.read_csv(f)

print("=" * 80)
print("  Binance Vision 5-Minute Metrics 原始文件结构 (2024-01-15):")
print("=" * 80)
print(f"  总行数: {len(df_raw)} 行")
print(df_raw[['create_time', 'sum_open_interest', 'sum_open_interest_value']].head(15))
print("...")
print(df_raw[['create_time', 'sum_open_interest', 'sum_open_interest_value']].tail(5))

# Test Aggregation Logic
# For each hour (00:00 to 23:00), which row is selected?
df_raw['dt'] = pd.to_datetime(df_raw['create_time'])
df_raw['hour_dt'] = df_raw['dt'].dt.floor('h')

# Groupby hour and take last
agg_last = df_raw.groupby('hour_dt').last()
print("\n聚合后的每个小时整点快照 (前 6 个小时):")
for h_dt, row in agg_last.head(6).iterrows():
    print(f"  小时 Bar: {h_dt.strftime('%Y-%m-%d %H:%M:%S')} -> 采样的原始时间: {row['create_time']} | OI = {row['sum_open_interest_value']:,.0f}")

print("\n" + "=" * 80)
