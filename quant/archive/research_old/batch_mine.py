"""
批量遗传因子挖掘

对所有可用数据源运行遗传挖掘。
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import duckdb, pandas as pd, numpy as np
from scipy import stats
import talib
import warnings
warnings.filterwarnings('ignore')

# 复用 genetic_miner 的函数
from research.genetic_miner import compute_base_features, genetic_mine

con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)

# 定义要挖掘的数据源
configs = [
    # (name, query, fwd_period)
    ('BTC_1h', "SELECT ts as timestamp, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='1H' ORDER BY ts", 6),
    ('BTC_4h', "SELECT ts as timestamp, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H' ORDER BY ts", 6),
    ('ETH_4h', "SELECT ts as timestamp, open, high, low, close, vol FROM klines WHERE inst_id='ETH-USDT-SWAP' AND bar='4H' ORDER BY ts", 6),
    ('SPCX_5m', "SELECT timestamp, open, high, low, close, vol FROM spcx_5m ORDER BY timestamp", 12),
    ('SPCX_15m', "SELECT timestamp, open, high, low, close, vol FROM spcx_15m ORDER BY timestamp", 24),
]

all_results = {}

for name, query, fwd in configs:
    print('=' * 70)
    print(f'  Mining: {name} (fwd={fwd} bars)')
    print('=' * 70)

    df = con.execute(query).fetchdf()
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    df = df.set_index('timestamp')

    if 'spcx' in name.lower():
        df = df[df.index >= '2026-06-01']
    else:
        df = df[df.index >= '2020-01-01']

    if len(df) < 200:
        print(f'  Skipped: only {len(df)} bars')
        continue

    print(f'  Data: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}')

    results = genetic_mine(df, fwd_period=fwd, n_generations=2, n_top=10, n_children=30)

    # 保存
    results.sort(key=lambda x: abs(x['ic']), reverse=True)
    all_results[name] = results

    # Top 10
    print(f'\n  Top 10:')
    seen = set()
    rank = 0
    for r in results:
        if r['name'] in seen:
            continue
        seen.add(r['name'])
        rank += 1
        if rank > 10:
            break
        sig = '*' if r['p'] < 0.05 else ''
        print(f'    {rank}. {r["name"]:<35} IC={r["ic"]:>+.4f} p={r["p"]:.4f}{sig}')

    print()

con.close()

# 汇总
print('=' * 70)
print('  Summary: Best features per market')
print('=' * 70)
for name, results in all_results.items():
    seen = set()
    top = []
    for r in results:
        if r['name'] not in seen and r['p'] < 0.05:
            seen.add(r['name'])
            top.append(r)
        if len(top) >= 3:
            break
    print(f'\n  {name}:')
    for r in top:
        print(f'    {r["name"]:<35} IC={r["ic"]:>+.4f}')

print()
print('=' * 70)
print('Done.')
