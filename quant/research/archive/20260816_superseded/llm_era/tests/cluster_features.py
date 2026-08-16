"""
特征相关性聚类

把 150 个显著特征去重，归入 ~12 个 Feature Family。
每个 Family 只保留一个代表 (IC 最高的)。

用法:
    cd D:/XNLH/quant
    python research/tests/cluster_features.py --market spcx --timeframe 15m
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')
sys.path.insert(0, 'D:/XNLH/quant/research/tests')

import pandas as pd
import numpy as np
from scipy.cluster.hierarchy import linkage, fcluster
from scipy.spatial.distance import squareform
import duckdb
from feature_scanner import compute_features

# 加载数据
con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)
df = con.execute('SELECT * FROM spcx_15m ORDER BY timestamp').fetchdf()
con.close()
df['timestamp'] = pd.to_datetime(df['timestamp'])
df = df.set_index('timestamp')

features = compute_features(df).dropna()
print(f'Features: {len(features.columns)}')

# 相关性矩阵
corr = features.corr(method='spearman')

# 层次聚类
dist = 1 - corr.abs()
np.fill_diagonal(dist.values, 0)
Z = linkage(squareform(dist.values, checks=False), method='average')
clusters = fcluster(Z, t=0.3, criterion='distance')
cluster_map = dict(zip(features.columns, clusters))

# 加载扫描结果
scan = pd.read_csv('D:/XNLH/quant/research/candidates_spcx_15m.csv')

# 按族分组
families = {}
for feat, cid in cluster_map.items():
    families.setdefault(cid, []).append(feat)

# 每族选代表
reps = []
for cid in sorted(families.keys()):
    members = families[cid]
    best_ic, best_feat, best_fwd = 0, members[0], 0
    for feat in members:
        fr = scan[scan['feature'] == feat]
        if not fr.empty:
            idx = fr['ic'].abs().idxmax()
            row = fr.loc[idx]
            if abs(row['ic']) > abs(best_ic):
                best_ic, best_feat, best_fwd = row['ic'], feat, int(row['fwd'])
    reps.append({
        'cluster': cid,
        'representative': best_feat,
        'ic': round(best_ic, 4),
        'fwd': best_fwd,
        'size': len(members),
        'members': ', '.join(members),
    })

reps.sort(key=lambda x: abs(x['ic']), reverse=True)

# 输出
print()
print('=' * 90)
print(f'  Feature Clustering: {len(features.columns)} features -> {len(reps)} families')
print('=' * 90)
print()
print(f'  {"#":<4} {"Representative":<22} {"IC":>8} {"Fwd":>5} {"Size":>5}  Members')
print(f'  {"-"*85}')

for i, r in enumerate(reps):
    members_short = r['members'][:60]
    if len(r['members']) > 60:
        members_short += '...'
    print(f'  {i+1:<4} {r["representative"]:<22} {r["ic"]:>+8.4f} {r["fwd"]:>5} {r["size"]:>5}  {members_short}')

# 保存
rep_df = pd.DataFrame(reps)
rep_df.to_csv('D:/XNLH/quant/research/spcx_15m_families.csv', index=False)
print()
print(f'  Saved to research/spcx_15m_families.csv')
print('=' * 90)
