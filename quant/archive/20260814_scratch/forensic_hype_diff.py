"""
Forensic Investigation: Why did HYPE differ between fresh pull and restored DB?
"""
import requests
import io
import zipfile
import csv
import sqlite3
import pandas as pd
import numpy as np

# 1. Load HYPE from restored DB
conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
df_k_restored = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='HYPE' ORDER BY ts", conn)
df_oi_restored = pd.read_sql("SELECT ts, oi, oi_value FROM open_interest WHERE symbol='HYPE' ORDER BY ts", conn)
conn.close()

print("=" * 80)
print("  HYPE 数据溯源比对: 恢复库 vs 币安官方 Vision 原始数据")
print("=" * 80)

print(f"恢复库 HYPE K线: {len(df_k_restored)} 行 ({df_k_restored['ts'].iloc[0]} ~ {df_k_restored['ts'].iloc[-1]})")
print(f"恢复库 HYPE OI : {len(df_oi_restored)} 行 ({df_oi_restored['ts'].iloc[0]} ~ {df_oi_restored['ts'].iloc[-1]})")

# Check the first 10 rows of OI in restored DB
print("\n恢复库 HYPE OI 前 5 行:")
print(df_oi_restored.head(5))

# Check whether 'oi' is coin count or USD, and whether 'oi_value' is USD
print("\n恢复库 HYPE OI 统计:")
print(f"  oi (持仓币数) 均值: {df_oi_restored['oi'].mean():,.2f}")
print(f"  oi_value (美元价值) 均值: {df_oi_restored['oi_value'].mean():,.2f}")

# Now let's download HYPE official Vision metrics for 2025-06-01
url = "https://data.binance.vision/data/futures/um/daily/metrics/HYPEUSDT/HYPEUSDT-metrics-2025-06-01.zip"
r = requests.get(url, timeout=10)
print(f"\n下载 2025-06-01 官方 Metrics 结果: Status {r.status_code}")
if r.status_code == 200:
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    df_raw_metrics = pd.read_csv(zf.open(zf.namelist()[0]))
    print("官方 Vision 2025-06-01 前 5 行:")
    print(df_raw_metrics[['create_time', 'symbol', 'sum_open_interest', 'sum_open_interest_value']].head(5))
    
    # Check :00 vs :55
    m_00 = df_raw_metrics[df_raw_metrics['create_time'].str.endswith(':00:00')]
    m_55 = df_raw_metrics[df_raw_metrics['create_time'].str.endswith(':55:00')]
    print("\n官方 :00:00 行:")
    print(m_00[['create_time', 'sum_open_interest', 'sum_open_interest_value']].head(3))
    print("\n官方 :55:00 行:")
    print(m_55[['create_time', 'sum_open_interest', 'sum_open_interest_value']].head(3))

