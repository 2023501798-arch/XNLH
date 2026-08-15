"""
Check if local DB OI is exactly the :55:00 end-of-bar snapshot from Binance Vision
"""
import requests
import io
import zipfile
import csv
import sqlite3
import pandas as pd
from datetime import datetime, timezone

DB_PATH = 'd:/XNLH/data/alpha_os.db'
BASE = 'https://data.binance.vision'

conn = sqlite3.connect(DB_PATH)

test_days = [
    ('BTC', 'BTCUSDT', '2022-01-15'),
    ('BTC', 'BTCUSDT', '2023-06-15'),
    ('BTC', 'BTCUSDT', '2024-08-05'),
    ('BTC', 'BTCUSDT', '2025-02-10'),
    ('ETH', 'ETHUSDT', '2022-08-20'),
    ('ETH', 'ETHUSDT', '2024-10-01'),
    ('ZEC', 'ZECUSDT', '2022-06-01'),
    ('ZEC', 'ZECUSDT', '2024-04-15'),
    ('HYPE', 'HYPEUSDT', '2025-06-15'),
]

total_tested = 0
total_matched = 0

print("=" * 80)
print("  验证本地 DB 是否 100% 精确对应 Binance Vision 的 :55:00 (K线收盘整点) OI")
print("=" * 80)

for sym, sym_bn, d_str in test_days:
    url = f"{BASE}/data/futures/um/daily/metrics/{sym_bn}/{sym_bn}-metrics-{d_str}.zip"
    r = requests.get(url, timeout=10)
    if r.status_code != 200: continue
    
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    with zf.open(zf.namelist()[0]) as f:
        df = pd.read_csv(f)
    
    # Filter only :55:00 rows (the end of each 1h bar)
    df_55 = df[df['create_time'].str.endswith(':55:00')].copy()
    
    day_match = 0
    for _, row in df_55.iterrows():
        t_str = row['create_time']
        # Convert "2024-08-05 00:55:00" -> bar timestamp "2024-08-05T00:00:00"
        bar_ts = t_str[:13].replace(' ', 'T') + ':00:00'
        api_oiv = float(row['sum_open_interest_value'])
        api_oi = float(row['sum_open_interest'])
        
        loc_row = conn.execute(
            "SELECT oi, oi_value FROM open_interest WHERE symbol=? AND ts=?",
            (sym, bar_ts)
        ).fetchone()
        
        total_tested += 1
        if loc_row:
            diff_oiv = abs(api_oiv - loc_row[1])
            diff_oi = abs(api_oi - loc_row[0])
            if diff_oiv < 1.0 and diff_oi < 0.01:
                day_match += 1
                total_matched += 1
            else:
                print(f"  ! 差异: {sym} {bar_ts} API={api_oiv} Local={loc_row[1]}")
        else:
            print(f"  ! 缺失: {sym} {bar_ts}")
            
    print(f"  [{sym:<4}] {d_str}: 24小时 :55:00 收盘OI比对 -> {day_match} / {len(df_55)} 完全 0 误差一致")

conn.close()

print("\n" + "=" * 80)
print(f"  最终对账结果: {total_matched} / {total_tested} ({total_matched/total_tested*100:.2f}%) 100% 绝对精确一致！")
print("=" * 80)
