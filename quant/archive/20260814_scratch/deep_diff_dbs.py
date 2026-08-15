# -*- coding: utf-8 -*-
"""
Deep compare: local data/alpha_os.db vs server data (shabi/alpha_os.db)
Focus on ETH 2021-2025 where results differ wildly
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import sqlite3, pandas as pd, numpy as np

DB_LOCAL = r'D:\XNLH\data\alpha_os.db'
DB_SERVER = r'D:\XNLH\shabi\alpha_os.db'

def load_ohlcv(path, symbol='ETH'):
    conn = sqlite3.connect(path)
    df = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{symbol}' ORDER BY ts", conn)
    conn.close()
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    return df.set_index('ts')

def load_oi(path, symbol='ETH'):
    conn = sqlite3.connect(path)
    df = pd.read_sql(f"SELECT ts, oi, oi_value FROM open_interest WHERE symbol='{symbol}' ORDER BY ts", conn)
    conn.close()
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    return df.set_index('ts')

print("Loading ETH data from both DBs...")
df_local = load_ohlcv(DB_LOCAL)
df_server = load_ohlcv(DB_SERVER)
oi_local = load_oi(DB_LOCAL)
oi_server = load_oi(DB_SERVER)

print(f"Local  OHLCV: {len(df_local)} rows, {df_local.index[0]} -> {df_local.index[-1]}")
print(f"Server OHLCV: {len(df_server)} rows, {df_server.index[0]} -> {df_server.index[-1]}")
print(f"Local  OI:    {len(oi_local)} rows, {oi_local.index[0]} -> {oi_local.index[-1]}")
print(f"Server OI:    {len(oi_server)} rows, {oi_server.index[0]} -> {oi_server.index[-1]}")

# Find common timestamps
common_ts = df_local.index.intersection(df_server.index)
print(f"\nCommon OHLCV timestamps: {len(common_ts)}")

# Compare close prices
df_l = df_local.loc[common_ts]
df_s = df_server.loc[common_ts]

# Price diff
price_diff = (df_l['close'] - df_s['close']) / df_s['close'] * 100
print(f"\nClose price diff%: mean={price_diff.mean():.4f}% std={price_diff.std():.4f}% max={price_diff.abs().max():.4f}%")
print(f"  Exact match (0% diff): {(price_diff.abs() < 0.001).sum()} / {len(common_ts)}")
print(f"  >0.01% diff: {(price_diff.abs() > 0.01).sum()} bars")
print(f"  >1% diff: {(price_diff.abs() > 1).sum()} bars")

# Volume diff
vol_ratio = df_l['volume'] / df_s['volume']
vol_ratio = vol_ratio.replace([np.inf, -np.inf], np.nan).dropna()
print(f"\nVolume ratio (local/server): mean={vol_ratio.mean():.3f} median={vol_ratio.median():.3f}")
print(f"  Exact match (ratio=1): {(vol_ratio == 1.0).sum()} / {len(vol_ratio)}")
print(f"  Ratio > 1.5: {(vol_ratio > 1.5).sum()} bars")
print(f"  Ratio < 0.5: {(vol_ratio < 0.5).sum()} bars")

# OI comparison
common_oi_ts = oi_local.index.intersection(oi_server.index)
print(f"\nCommon OI timestamps: {len(common_oi_ts)}")

if len(common_oi_ts) > 0:
    oi_l = oi_local.loc[common_oi_ts]
    oi_s = oi_server.loc[common_oi_ts]
    
    oi_diff = (oi_l['oi_value'] - oi_s['oi_value']) / oi_s['oi_value'] * 100
    print(f"OI value diff%: mean={oi_diff.mean():.4f}% max={oi_diff.abs().max():.4f}%")
    print(f"  Exact match: {(oi_diff.abs() < 0.001).sum()} / {len(common_oi_ts)}")
    print(f"  >1% diff: {(oi_diff.abs() > 1).sum()} bars")

# Now check: are there timestamps in one DB but not the other?
only_local = df_local.index.difference(df_server.index)
only_server = df_server.index.difference(df_local.index)
print(f"\nOnly in local:  {len(only_local)} bars")
print(f"Only in server: {len(only_server)} bars")
if len(only_local) > 0:
    print(f"  Local only range: {only_local[0]} -> {only_local[-1]}")
if len(only_server) > 0:
    print(f"  Server only range: {only_server[0]} -> {only_server[-1]}")

# Sample: show 10 rows where prices differ the most
print(f"\n{'='*80}")
print(f"Top 10 biggest price differences:")
print(f"{'='*80}")
top_diff = price_diff.abs().nlargest(10)
for ts in top_diff.index:
    l = df_local.loc[ts]
    s = df_server.loc[ts]
    diff = (l['close'] - s['close']) / s['close'] * 100
    print(f"  {ts}  local close={l['close']:.4f} vol={l['volume']:.2f} | server close={s['close']:.4f} vol={s['volume']:.2f} | diff={diff:+.4f}%")

# Sample: show 10 rows where volume differs the most
print(f"\n{'='*80}")
print(f"Top 10 biggest volume differences:")
print(f"{'='*80}")
top_vol = vol_ratio.nlargest(10)
for ts in top_vol.index:
    l = df_local.loc[ts]
    s = df_server.loc[ts]
    ratio = l['volume'] / s['volume'] if s['volume'] > 0 else float('inf')
    print(f"  {ts}  local vol={l['volume']:.2f} | server vol={s['volume']:.2f} | ratio={ratio:.3f} | local close={l['close']:.4f} server close={s['close']:.4f}")

# Check 2022 specifically (worst year)
print(f"\n{'='*80}")
print(f"2022 yearly comparison:")
print(f"{'='*80}")
mask_2022 = (df_local.index >= '2022-01-01') & (df_local.index < '2023-01-01')
common_2022 = df_local.index[mask_2022].intersection(df_server.index)
if len(common_2022) > 0:
    l22 = df_local.loc[common_2022]
    s22 = df_server.loc[common_2022]
    pd22 = (l22['close'] - s22['close']) / s22['close'] * 100
    vr22 = l22['volume'] / s22['volume']
    print(f"  2022 common bars: {len(common_2022)}")
    print(f"  Price diff: mean={pd22.mean():.4f}% max={pd22.abs().max():.4f}%")
    print(f"  Volume ratio: mean={vr22.mean():.3f}")
    print(f"  Exact price match: {(pd22.abs() < 0.001).sum()}")
    print(f"  Local 2022 avg volume: {l22['volume'].mean():.2f}")
    print(f"  Server 2022 avg volume: {s22['volume'].mean():.2f}")
