"""
Find the exact start and end timestamps of the 8-hour shift in alpha_os.db
========================================================================
Scan month-by-month and find the exact boundary where the shift starts/ends.
"""
import sys, os, sqlite3, pandas as pd, numpy as np
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding='utf-8')

LOCAL_DB = 'd:/XNLH/data/alpha_os.db'
FRESH_DB = 'd:/XNLH/quant/scratch/_fresh_data2.db'

conn_l = sqlite3.connect(LOCAL_DB)
conn_f = sqlite3.connect(FRESH_DB)

print("=" * 110)
print("  【alpha_os.db K线时区错位全历史区间扫描（逐月精确定位）】")
print("=" * 110)

symbols = ['ETH', 'BTC', 'HYPE']

for sym in symbols:
    print(f"\n▶ 标的: 【{sym}】")
    print("-" * 110)
    print(f"   月份      | 本地行数 |  最佳偏移  | 匹配率 (Close diff < $0.5) | 判定状态")
    print("   " + "-" * 75)
    
    df_l = pd.read_sql(f"SELECT ts, open, close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts ASC", conn_l)
    df_f = pd.read_sql(f"SELECT ts, open, close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts ASC", conn_f)
    
    if df_l.empty or df_f.empty:
        print(f"   无数据 (skip)")
        continue
        
    df_l['dt'] = pd.to_datetime(df_l['ts'])
    df_f['dt'] = pd.to_datetime(df_f['ts'])
    
    # 提取月份列表
    df_l['month'] = df_l['dt'].dt.strftime('%Y-%m')
    months = sorted(df_l['month'].unique())
    
    for m in months:
        sub_l = df_l[df_l['month'] == m]
        if sub_l.empty: continue
        
        # 针对每个月，测试 offset 0h, -8h, +8h
        best_off = 0
        best_pct = 0
        
        for off_h in [-8, 0, 8]:
            sub_l_shifted = sub_l.copy()
            sub_l_shifted['dt_shift'] = sub_l_shifted['dt'] + pd.Timedelta(hours=off_h)
            
            merged = sub_l_shifted.merge(df_f, left_on='dt_shift', right_on='dt', suffixes=('_l', '_f'))
            if not merged.empty:
                diff = (merged['close_l'] - merged['close_f']).abs()
                pct = (diff < 1.0).sum() / len(merged) * 100
                if pct > best_pct:
                    best_pct = pct
                    best_off = off_h
                    
        if best_off == -8:
            status = "🚨 错位（存了北京时间 UTC+8，需 -8h）"
        elif best_off == 0:
            status = "✅ 正常（标准 UTC 时间）"
        else:
            status = f"❓ 其他偏移 ({best_off}h)"
            
        print(f"   {m:<9} | {len(sub_l):>6} 行 | {best_off:>+5}h   | {best_pct:>23.1f}% | {status}")

# 进一步找出最早一根和最晚一根 K 线的具体时间戳
print("\n" + "=" * 110)
print("  【各标的最早/最晚错位 Bar 的物理边界】")
print("=" * 110)

for sym in symbols:
    df_l = pd.read_sql(f"SELECT min(ts) as min_ts, max(ts) as max_ts, count(*) as cnt FROM ohlcv_1h WHERE symbol='{sym}'", conn_l)
    print(f"  • {sym:<5} 本地总记录数: {df_l.iloc[0]['cnt']:>6} 行 | 记录起点: {df_l.iloc[0]['min_ts']} | 记录终点: {df_l.iloc[0]['max_ts']}")

conn_l.close()
conn_f.close()
print("=" * 110)
