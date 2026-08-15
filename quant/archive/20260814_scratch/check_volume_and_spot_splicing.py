"""
Check Volume and Close Price match between alpha_os.db and Binance Vision Futures (UM) vs Spot
"""
import sys, os
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

import sqlite3
import pandas as pd
import requests, io, zipfile, csv
from datetime import datetime, timezone

DB_PATH = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB_PATH)

print("=" * 95)
print("  【紧急核验】检查 alpha_os.db 中 2025-05 到 2025-07 的 Volume 量级与 Close 价格")
print("=" * 95)

# 1. Check local Volume and Close
df_k_btc = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='BTC' AND ts >= '2025-04-01' AND ts <= '2025-08-01' ORDER BY ts ASC", conn)
df_k_btc['ts_dt'] = pd.to_datetime(df_k_btc['ts'])
df_k_btc['month'] = df_k_btc['ts_dt'].dt.strftime('%Y-%m')

print("\n1. 本地数据库 BTC 逐月 Volume 与 Close 均值:")
print(df_k_btc.groupby('month').agg({'volume': ['count', 'mean', 'min', 'max'], 'close': ['mean', 'min', 'max']}))

# 2. Compare 2025-06-15 BTC with Binance Futures Vision AND Binance Spot Vision
date_str = '2025-06-15'
futures_url = f"https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1h/BTCUSDT-1h-{date_str}.zip"
spot_url = f"https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1h/BTCUSDT-1h-{date_str}.zip"

# Download Futures
r_f = requests.get(futures_url, timeout=10)
futures_k = {}
if r_f.status_code == 200:
    zf = zipfile.ZipFile(io.BytesIO(r_f.content))
    with zf.open(zf.namelist()[0]) as f:
        reader = csv.reader(io.TextIOWrapper(f))
        for row in reader:
            if len(row) < 6 or row[0] == 'open_time': continue
            ot_ms = int(row[0])
            dt_str = datetime.fromtimestamp(ot_ms/1000, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
            futures_k[dt_str] = {'open': float(row[1]), 'close': float(row[4]), 'vol': float(row[5])}

# Download Spot
r_s = requests.get(spot_url, timeout=10)
spot_k = {}
if r_s.status_code == 200:
    zf = zipfile.ZipFile(io.BytesIO(r_s.content))
    with zf.open(zf.namelist()[0]) as f:
        reader = csv.reader(io.TextIOWrapper(f))
        for row in reader:
            if len(row) < 6 or row[0] == 'open_time': continue
            ot_ms = int(row[0])
            dt_str = datetime.fromtimestamp(ot_ms/1000, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
            spot_k[dt_str] = {'open': float(row[1]), 'close': float(row[4]), 'vol': float(row[5])}

df_local_day = pd.read_sql(f"SELECT ts, open, close, volume FROM ohlcv_1h WHERE symbol='BTC' AND ts LIKE '{date_str}%' ORDER BY ts", conn)

print(f"\n2. 比对 2025-06-15 BTC (本地库 vs 官方合约Futures vs 官方现货Spot):")
print(f"   {'时间(UTC)':<20} {'本地Close':>11} {'合约Vision':>11} {'现货Vision':>11} {'本地Vol':>10} {'合约Vol':>10} {'现货Vol':>10}")
print("   " + "-" * 90)

for _, row in df_local_day.head(8).iterrows():
    ts = row['ts']
    l_c = row['close']
    l_v = row['volume']
    f_c = futures_k.get(ts, {}).get('close', None)
    f_v = futures_k.get(ts, {}).get('vol', None)
    s_c = spot_k.get(ts, {}).get('close', None)
    s_v = spot_k.get(ts, {}).get('vol', None)
    print(f"   {ts:<20} {l_c:>11.2f} {f_c if f_c else 0:>11.2f} {s_c if s_c else 0:>11.2f} {l_v:>10.1f} {f_v if f_v else 0:>10.1f} {s_v if s_v else 0:>10.1f}")

conn.close()
