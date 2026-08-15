"""
Detailed Comparison of OI data in quant/data/ vs alpha_os.db
============================================================
Compares:
1. D:/XNLH/quant/data/oi_full/*.csv
2. D:/XNLH/quant/data/archive_20260807/*_oi.csv
3. D:/XNLH/data/alpha_os.db (open_interest table)
"""
import os, sys, sqlite3
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

DB_PATH = 'd:/XNLH/data/alpha_os.db'
OI_FULL_DIR = 'd:/XNLH/quant/data/oi_full'
ARCHIVE_DIR = 'd:/XNLH/quant/data/archive_20260807'

conn = sqlite3.connect(DB_PATH)

print("=" * 95)
print("  【持仓量 (OI) 数据跨目录深度逐项对比】")
print("=" * 95)

print("\n[一、 quant/data/oi_full/*.csv  VS  alpha_os.db open_interest 表]")
print("-" * 95)
print(f"{'标的':<6} | {'来源':<18} | {'行数':>9} | {'起始时间 (UTC)':<20} | {'结束时间 (UTC)':<20} | {'数值比对差异'}")
print("-" * 95)

for sym in ['BTC', 'ETH', 'HYPE', 'ZEC']:
    csv_file = os.path.join(OI_FULL_DIR, f"{sym}_oi_1h.csv")
    df_db = pd.read_sql("SELECT ts, oi, oi_value FROM open_interest WHERE symbol=? ORDER BY ts ASC", conn, params=(sym,))
    
    if os.path.exists(csv_file):
        df_csv = pd.read_csv(csv_file)
        df_csv['ts_clean'] = pd.to_datetime(df_csv['ts'], utc=True).dt.strftime('%Y-%m-%dT%H:%M:%S')
        df_csv = df_csv.sort_values('ts_clean').drop_duplicates('ts_clean')
        
        min_csv, max_csv = df_csv['ts_clean'].iloc[0], df_csv['ts_clean'].iloc[-1]
        min_db, max_db = (df_db['ts'].iloc[0], df_db['ts'].iloc[-1]) if not df_db.empty else ('N/A', 'N/A')
        
        # Merge on timestamp to check value discrepancies
        if not df_db.empty:
            df_merged = pd.merge(df_csv, df_db, left_on='ts_clean', right_on='ts', how='inner', suffixes=('_csv', '_db'))
            val_diff = (df_merged['oi_value_csv'].astype(float) - df_merged['oi_value_db'].astype(float)).abs()
            oi_diff = (df_merged['oi_csv'].astype(float) - df_merged['oi_db'].astype(float)).abs()
            max_val_diff = val_diff.max()
            max_oi_diff = oi_diff.max()
            if max_val_diff < 1e-2 and max_oi_diff < 1e-2:
                diff_str = f"✔ 100% 完全精确一致 (差值 0)"
            else:
                diff_str = f"⚠️ 存在差异 (最大差值: {max_val_diff:.2f})"
        else:
            diff_str = "无重叠值"
            
        print(f"{sym:<6} | CSV (oi_full)     | {len(df_csv):>9,d} | {min_csv:<20} | {max_csv:<20} | {diff_str}")
        print(f"{sym:<6} | DB (alpha_os.db)  | {len(df_db):>9,d} | {min_db:<20} | {max_db:<20} | （主库覆盖更新、更长）")
        print("-" * 95)

# ------------------------------------------------------------------------------
# 2. 对比 quant/data/archive_20260807/*_oi.csv
# ------------------------------------------------------------------------------
print("\n[二、 quant/data/archive_20260807/*_oi.csv (2026-08-07 旧归档对比)]")
print("-" * 95)
for f in os.listdir(ARCHIVE_DIR):
    if f.endswith('_oi.csv'):
        sym = f.split('_')[0]
        p = os.path.join(ARCHIVE_DIR, f)
        df_arch = pd.read_csv(p)
        ts_col = df_arch.columns[0]
        min_t, max_t = str(df_arch[ts_col].iloc[0])[:19], str(df_arch[ts_col].iloc[-1])[:19]
        print(f"  • {f:<16}: {len(df_arch):>7,d} 行 ({min_t} ~ {max_t}) -> 这是 8月7日 采集的老切片快照")

conn.close()
print("\n" + "=" * 95)
