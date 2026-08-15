"""
Analyze Volatility and Market Characteristics of High-Beta Perps (SNDK, MU, NVDA, SOXL).
"""
import sys, os, time, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df = pd.read_sql('SELECT * FROM ohlcv_1h', con)
df['ts'] = pd.to_datetime(df['ts'])
con.close()

print("=" * 95)
print("  【高成交量热门标的波动率与微观特征 (SNDK / MU / NVDA / SOXL)】")
print("=" * 95)
print(f"{'标的 (Symbol)':14s} | {'数据条数':10s} | {'时间区间 (Range)':35s} | {'年化波动率':12s} | {'最新价'}")
print("-" * 95)

for sym, g in df.groupby('symbol'):
    g = g.sort_values('ts')
    t_min = str(g['ts'].min())[:16]
    t_max = str(g['ts'].max())[:16]
    ann_vol = g['close'].pct_change().std() * np.sqrt(24 * 365) * 100
    last_p = g['close'].iloc[-1]
    print(f"{sym:14s} | {len(g):10,d} | {t_min} ~ {t_max} | {ann_vol:10.1f}% | ${last_p:.2f}")

print("=" * 95)
