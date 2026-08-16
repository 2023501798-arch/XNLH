"""
Event Research Platform — BTC Crash Recovery Scanner

扫描所有可用资产，测试 BTC 暴跌后谁恢复最快。
生成 "BTC Crash Recovery Leaderboard"。

用法:
    cd D:/XNLH/quant
    python research/tests/event_scanner.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import duckdb, pandas as pd, numpy as np
from scipy import stats
from datetime import datetime

con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)

# BTC
btc = con.execute("SELECT ts, close FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
btc['ts'] = pd.to_datetime(btc['ts'])
btc = btc.set_index('ts')
btc_ret = btc['close'].pct_change()

# 所有可用资产
all_assets = con.execute("SELECT DISTINCT inst_id FROM klines WHERE bar='1H'").fetchdf()['inst_id'].tolist()
all_assets = [a for a in all_assets if a != 'BTC-USDT-SWAP']

THRESHOLD = -0.02
COST = 0.0014
HOLDS = [1, 2, 4, 8]

print('=' * 80)
print(f'  BTC Crash Recovery Leaderboard')
print(f'  Trigger: BTC 1h < {THRESHOLD*100:.0f}%')
print(f'  Data: All available history')
print(f'  Scanning {len(all_assets)} assets...')
print('=' * 80)

results = []
for inst_id in all_assets:
    df = con.execute(f"SELECT ts, close FROM klines WHERE inst_id='{inst_id}' AND bar='1H' ORDER BY ts").fetchdf()
    if df.empty or len(df) < 500:
        continue
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')

    aligned = pd.concat([btc_ret, df['close']], axis=1).dropna()
    aligned.columns = ['btc', 'target']
    if len(aligned) < 500:
        continue

    name = inst_id.replace('-USDT-SWAP', '')

    # BTC crash events
    mask = aligned['btc'] < THRESHOLD
    times = aligned[mask].index
    if len(times) < 10:
        continue

    # 计算每个持有期的收益
    hold_results = {}
    for hold in HOLDS:
        rets = []
        for t in times:
            idx = aligned.index.get_loc(t)
            if idx + hold < len(aligned):
                r = (aligned['target'].iloc[idx+hold] / aligned['target'].iloc[idx] - 1 - COST) * 100
                rets.append(r)
        if len(rets) < 10:
            continue
        arr = np.array(rets)
        t_stat, p = stats.ttest_1samp(arr, 0)
        hold_results[hold] = {
            'mean': arr.mean(),
            'wr': (arr > 0).mean() * 100,
            'n': len(arr),
            'p': p,
            't': t_stat,
        }

    if not hold_results:
        continue

    # 最佳持有期
    best_hold = max(hold_results.keys(), key=lambda h: hold_results[h]['mean'])
    best = hold_results[best_hold]

    results.append({
        'name': name,
        'inst_id': inst_id,
        'best_hold': best_hold,
        'mean': best['mean'],
        'wr': best['wr'],
        'n': best['n'],
        'p': best['p'],
        't': best['t'],
        'hold_results': hold_results,
    })

con.close()

# 排序
results.sort(key=lambda x: x['mean'], reverse=True)

# 输出
print()
print(f'  {"Rank":<5} {"Asset":<10} {"Best Hold":>10} {"E(trade)":>10} {"WR":>6} {"N":>5} {"p-val":>8} {"t-stat":>8}')
print(f'  {"-"*65}')

for i, r in enumerate(results):
    sig = '*' if r['p'] < 0.05 else ''
    print(f'  {i+1:<5} {r["name"]:<10} {r["best_hold"]:>9}h {r["mean"]:>+9.3f}% {r["wr"]:>5.0f}% {r["n"]:>5} {r["p"]:>7.4f}{sig} {r["t"]:>+7.2f}')

# 分类
print()
print('  Classification:')
significant = [r for r in results if r['p'] < 0.05 and r['mean'] > 0]
promising = [r for r in results if r['p'] < 0.1 and r['mean'] > 0 and r not in significant]
negative = [r for r in results if r['mean'] < 0]

print(f'    Significant (p<0.05, positive): {len(significant)}')
for r in significant:
    print(f'      {r["name"]}: E={r["mean"]:+.3f}%, hold={r["best_hold"]}h, N={r["n"]}')

print(f'    Promising (p<0.1, positive): {len(promising)}')
for r in promising:
    print(f'      {r["name"]}: E={r["mean"]:+.3f}%, hold={r["best_hold"]}h, N={r["n"]}')

print(f'    Negative (E<0): {len(negative)}')
for r in negative[:5]:
    print(f'      {r["name"]}: E={r["mean"]:+.3f}%')

# 热力图 (top 10)
print()
print('  Recovery Heatmap (top 10):')
print(f'  {"Asset":<10}', end='')
for h in HOLDS:
    print(f' {"+"+str(h)+"h":>8}', end='')
print()
print(f'  {"-"*45}')
for r in results[:10]:
    print(f'  {r["name"]:<10}', end='')
    for h in HOLDS:
        if h in r['hold_results']:
            val = r['hold_results'][h]['mean']
            sig = '*' if r['hold_results'][h]['p'] < 0.05 else ' '
            print(f' {val:>+7.2f}{sig}', end='')
        else:
            print(f' {"N/A":>8}', end='')
    print()

print()
print('=' * 80)
