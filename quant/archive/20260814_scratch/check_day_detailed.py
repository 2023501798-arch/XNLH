"""
Check exact values on 2025-04-15, 2025-05-15, 2025-06-15, 2026-06-15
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

def check_day_detailed(sym, date_str):
    bn_sym = f"{sym}USDT"
    m_url = f"https://data.binance.vision/data/futures/um/daily/metrics/{bn_sym}/{bn_sym}-metrics-{date_str}.zip"
    r_m = requests.get(m_url, timeout=10)
    print(f"\n{'='*80}")
    print(f"  详细比对: {sym} @ {date_str} (Vision URL: {m_url} -> Status {r_m.status_code})")
    print(f"{'='*80}")
    
    vision_rows = []
    if r_m.status_code == 200:
        zf = zipfile.ZipFile(io.BytesIO(r_m.content))
        with zf.open(zf.namelist()[0]) as f:
            reader = csv.DictReader(io.TextIOWrapper(f))
            for row in reader:
                ct = row.get('create_time', '')
                if ct.endswith(':55:00'):
                    hour_ts = ct[:13].replace(' ', 'T') + ':00:00'
                    vision_rows.append({
                        'ts': hour_ts,
                        'v_tok': float(row.get('sum_open_interest', 0)),
                        'v_val': float(row.get('sum_open_interest_value', 0))
                    })
    df_v = pd.DataFrame(vision_rows)
    df_l = pd.read_sql(f"SELECT ts, oi as l_tok, oi_value as l_val FROM open_interest WHERE symbol='{sym}' AND ts LIKE '{date_str}%' ORDER BY ts", conn)
    
    merged = pd.merge(df_v, df_l, on='ts', how='outer').sort_values('ts')
    print(merged.head(6))
    if not merged.empty:
        # Check matching
        val_diff = (merged['v_val'] - merged['l_val']).abs()
        print(f"  --> USDT价值最大绝对差值: {val_diff.max():,.2f}")
        print(f"  --> USDT价值均值: 官方={merged['v_val'].mean():,.2f}, 本地={merged['l_val'].mean():,.2f}")

for sym in ['BTC', 'ETH']:
    for d in ['2023-08-15', '2025-04-15', '2025-05-15', '2025-06-15', '2026-06-15']:
        check_day_detailed(sym, d)

conn.close()
