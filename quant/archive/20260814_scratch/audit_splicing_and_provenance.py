"""
Comprehensive Forensic Audit:
1. Is alpha_os.db spliced together before and after 2025-05/2025-06?
2. Compare 2025-06 ~ 2026-08 (Live Collector) vs Binance Vision Official Archive.
3. Compare 2021-01 ~ 2025-05 (Historical) vs Binance Vision Official Archive.
"""
import sys, os
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
import requests, io, zipfile, csv
from datetime import datetime, timezone

DB_PATH = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB_PATH)

print("=" * 95)
print("  【深度数据血统审计】2025.5 前后数据拼接检查 & 官方 Vision 与实盘抓取逐行比对")
print("=" * 95)

# ==============================================================================
# 1. 检查 2025-05 前后数据是否有拼接痕迹 (Splicing Check)
# ==============================================================================
print("\n[PART 1: 检查 2025-05 前后（2025-04 ~ 2025-07）的数据特征、格式与连续性]")

for sym in ['BTC', 'ETH']:
    df_k = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '2025-04-01' AND ts <= '2025-07-31' ORDER BY ts ASC", conn)
    df_oi = pd.read_sql(f"SELECT ts, oi, oi_value FROM open_interest WHERE symbol='{sym}' AND ts >= '2025-04-01' AND ts <= '2025-07-31' ORDER BY ts ASC", conn)
    
    print(f"\n───────────────────────────────────────────────────────────────────────────────")
    print(f"  █ 标的: {sym} (检查 2025-04-01 ~ 2025-07-31)")
    print(f"───────────────────────────────────────────────────────────────────────────────")
    print(f"  K线总行数: {len(df_k)} | OI总行数: {len(df_oi)}")
    
    # Check timestamp format variations
    k_formats = df_k['ts'].apply(lambda x: 'T' if 'T' in x else (' ' if ' ' in x else 'other')).value_counts().to_dict()
    oi_formats = df_oi['ts'].apply(lambda x: 'T' if 'T' in x else (' ' if ' ' in x else 'other')).value_counts().to_dict()
    print(f"  K线时间戳格式分布: {k_formats}")
    print(f"  OI时间戳格式分布 : {oi_formats}")
    
    # Check OI magnitude around 2025-05-30 ~ 2025-06-05
    df_oi['ts_dt'] = pd.to_datetime(df_oi['ts'])
    df_oi['month'] = df_oi['ts_dt'].dt.strftime('%Y-%m')
    
    monthly_oi_stats = df_oi.groupby('month').agg({
        'oi': ['count', 'mean', 'min', 'max'],
        'oi_value': ['mean', 'min', 'max']
    })
    print(f"\n  各月份 OI 均值与量级统计 (是否存在断层跳变?):")
    for m, row in monthly_oi_stats.iterrows():
        print(f"    • {m}: 记录数={int(row[('oi','count')]):<4} | OI币数均值={row[('oi','mean')]:>12,.1f} | OI美元价值均值=${row[('oi_value','mean')]:>14,.1f}")

# ==============================================================================
# 2. 现场下载官方 Vision 数据并与本地库做 2025.6 之后 vs 2025.5 之前 对比
# ==============================================================================
print("\n" + "=" * 95)
print("  [PART 2: 官方 Binance Vision 归档 vs 本地 alpha_os.db 逐行物理比对]")
print("=" * 95)

def compare_day(sym, date_str):
    bn_sym = f"{sym}USDT"
    # Download K-line from Vision
    k_url = f"https://data.binance.vision/data/futures/um/daily/klines/{bn_sym}/1h/{bn_sym}-1h-{date_str}.zip"
    m_url = f"https://data.binance.vision/data/futures/um/daily/metrics/{bn_sym}/{bn_sym}-metrics-{date_str}.zip"
    
    # 1. Fetch Vision K-lines
    r_k = requests.get(k_url, timeout=10)
    vision_k = {}
    if r_k.status_code == 200:
        zf = zipfile.ZipFile(io.BytesIO(r_k.content))
        with zf.open(zf.namelist()[0]) as f:
            reader = csv.reader(io.TextIOWrapper(f))
            for row in reader:
                if len(row) < 6 or row[0] == 'open_time': continue
                ot_ms = int(row[0])
                dt_str = datetime.fromtimestamp(ot_ms/1000, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
                vision_k[dt_str] = (float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5]))
                
    # 2. Fetch Vision Metrics (OI)
    r_m = requests.get(m_url, timeout=10)
    vision_oi = {}
    if r_m.status_code == 200:
        zf = zipfile.ZipFile(io.BytesIO(r_m.content))
        with zf.open(zf.namelist()[0]) as f:
            reader = csv.DictReader(io.TextIOWrapper(f))
            for row in reader:
                ct = row.get('create_time', '')
                if ct.endswith(':55:00'):
                    hour_ts = ct[:13].replace(' ', 'T') + ':00:00'
                    vision_oi[hour_ts] = (float(row['sum_open_interest']), float(row['sum_open_interest_value']))
                    
    # 3. Read Local DB for that date
    local_k_df = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts LIKE '{date_str}%' ORDER BY ts", conn)
    local_oi_df = pd.read_sql(f"SELECT ts, oi, oi_value FROM open_interest WHERE symbol='{sym}' AND ts LIKE '{date_str}%' ORDER BY ts", conn)
    
    local_k = {row['ts']: (row['open'], row['high'], row['low'], row['close'], row['volume']) for _, row in local_k_df.iterrows()}
    local_oi = {row['ts']: (row['oi'], row['oi_value']) for _, row in local_oi_df.iterrows()}
    
    print(f"\n───────────────────────────────────────────────────────────────────────────────")
    print(f"  比对样本: 【{sym}】 日期: {date_str}")
    print(f"───────────────────────────────────────────────────────────────────────────────")
    
    # Compare K-lines
    k_matches = 0
    k_diffs = []
    for ts, v_vals in vision_k.items():
        if ts in local_k:
            l_vals = local_k[ts]
            close_diff = abs(v_vals[3] - l_vals[3])
            if close_diff < 0.01:
                k_matches += 1
            else:
                k_diffs.append((ts, v_vals[3], l_vals[3], close_diff))
        else:
            k_diffs.append((ts, v_vals[3], None, 'Missing in Local'))
            
    print(f"  K线对比: 官方共 {len(vision_k)} 根, 本地共 {len(local_k)} 根 | 100% 精确一致: {k_matches}/{len(vision_k)} 根")
    if k_diffs:
        print(f"    差异示例: {k_diffs[:2]}")
        
    # Compare OI
    oi_matches = 0
    oi_diffs = []
    for ts, v_vals in vision_oi.items():
        if ts in local_oi:
            l_vals = local_oi[ts]
            # check relative diff
            val_diff_pct = abs(v_vals[1] - l_vals[1]) / v_vals[1] * 100
            if val_diff_pct < 0.1: # within 0.1%
                oi_matches += 1
            else:
                oi_diffs.append((ts, v_vals[1], l_vals[1], val_diff_pct))
        else:
            oi_diffs.append((ts, v_vals[1], None, 'Missing in Local'))
            
    print(f"  OI 对比: 官方共 {len(vision_oi)} 根, 本地共 {len(local_oi)} 根 | 吻合(偏差<0.1%): {oi_matches}/{len(vision_oi)} 根")
    if oi_diffs:
        print(f"    差异示例: {oi_diffs[:2]}")

# Test 4 distinct dates:
# 1. 2023-08-15 (Deep Historical 2023)
# 2. 2025-04-15 (Before 2025.5)
# 3. 2025-06-15 (After 2025.6 - Live Universe start)
# 4. 2026-06-15 (Recent Live Running)
for sym in ['BTC', 'ETH']:
    compare_day(sym, '2023-08-15')
    compare_day(sym, '2025-04-15')
    compare_day(sym, '2025-06-15')
    compare_day(sym, '2026-06-15')

conn.close()
print("\n" + "=" * 95)
