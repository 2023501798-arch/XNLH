"""
Correlation & Clustering — 去相关筛选
=====================================
Sprint 3.2: 对 validated alphas 做相关性分析和层次聚类，
去掉重复 Alpha，保留独立的代表。

流程:
    1. 从 Registry 读取 validated alphas
    2. 计算每个 alpha 的因子值时间序列
    3. 计算因子相关性矩阵
    4. 层次聚类，保留每个 cluster 的最佳代表
    5. 输出独立 Alpha 列表

用法:
    python research/alpha_factory/correlation_cluster.py
"""

import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import duckdb
import pandas as pd
import numpy as np
from scipy import stats
from scipy.cluster.hierarchy import linkage, fcluster
from scipy.spatial.distance import squareform
from datetime import datetime
from pathlib import Path
import json
import time

from alpha.registry import AlphaRegistry
from research.alpha_factory.alpha_evaluator import (
    load_data, compute_base_features, evaluate_expression
)


# ============================================================
# 配置
# ============================================================

DB_PATH = 'D:/XNLH/data/market_data_server.duckdb'
REPORT_DIR = Path('D:/XNLH/quant/reports/alpha_cluster')
REPORT_DIR.mkdir(parents=True, exist_ok=True)

UNIVERSE = [
    'BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'SOL-USDT-SWAP',
    'HYPE-USDT-SWAP', 'ZEC-USDT-SWAP',
    'MU-USDT-SWAP', 'SKHYNIX-USDT-SWAP', 'SNDK-USDT-SWAP',
    'SOXL-USDT-SWAP', 'SPCX-USDT-SWAP', 'XAU-USDT-SWAP',
]


# ============================================================
# 主流程
# ============================================================

def cluster_alphas(correlation_threshold=0.5, min_ic=0.01):
    """
    对 validated alphas 做相关性聚类。

    Args:
        correlation_threshold: 相关性阈值，|corr| > 此值的 alpha 被视为重复
        min_ic: 最小 |IC| 过滤
    """
    print("=" * 80)
    print("CORRELATION & CLUSTERING — Sprint 3.2")
    print("=" * 80)

    # 1. 从 Registry 读取 validated alphas
    print("\n[1] Loading validated alphas from registry...")
    registry = AlphaRegistry()

    # 读取报告获取表达式
    report_dir = Path('D:/XNLH/quant/reports/alpha_eval')
    reports = sorted(report_dir.glob('eval_*.json'))
    if not reports:
        print("No evaluation reports found!")
        return []

    with open(reports[-1]) as f:
        eval_report = json.load(f)

    # 筛选 validated alphas
    validated = [r for r in eval_report['results'] if r['status'] == 'validated']
    print(f"    {len(validated)} validated alphas")

    if len(validated) < 2:
        print("    Not enough alphas for clustering!")
        return validated

    # 2. 加载数据
    print("\n[2] Loading market data...")
    df, symbols = load_data()
    print(f"    {len(df)} rows, {len(symbols)} symbols")

    # 3. 预计算特征
    print("\n[3] Pre-computing features...")
    t0 = time.time()
    sym_data = {}
    for sym in symbols:
        g = df[df['inst_id'] == sym].sort_values('ts').reset_index(drop=True)
        if len(g) < 500:
            continue
        sym_data[sym] = {
            'df': g,
            'feat': compute_base_features(g),
            'close': g['close'].values.astype(np.float64),
            'ts': g['ts'].values,
        }
    print(f"    {len(sym_data)} symbols prepared in {time.time()-t0:.1f}s")

    # 4. 计算每个 alpha 的因子值
    print(f"\n[4] Computing factor values for {len(validated)} alphas...")
    alpha_values = {}
    alpha_meta = {}

    for idx, alpha in enumerate(validated):
        expr = alpha['expression']
        print(f"  [{idx+1}/{len(validated)}] {expr[:60]}...")

        # 合并所有 symbol 的因子值
        all_vals = []
        all_ts = []

        for sym, sd in sym_data.items():
            vals = evaluate_expression(expr, sd['feat'])
            if vals is None:
                continue
            n = len(vals)
            mask = np.isfinite(vals[:n])
            all_vals.extend(vals[:n][mask])
            all_ts.extend(sd['ts'][:n][mask])

        if len(all_vals) < 1000:
            print(f"    SKIP: insufficient data ({len(all_vals)} points)")
            continue

        alpha_values[expr] = np.array(all_vals)
        alpha_meta[expr] = {
            'ic': alpha['metrics']['ic'],
            'pf': alpha['metrics']['pf'],
            'sharpe': alpha['metrics']['sharpe'],
            'mdd': alpha['metrics']['mdd'],
            'trades': alpha['metrics']['trades'],
            'rank_ic': alpha['metrics'].get('rank_ic', 0),
        }

    print(f"    {len(alpha_values)} alphas with valid factor values")

    if len(alpha_values) < 2:
        print("    Not enough alphas for clustering!")
        return validated

    # 5. 计算相关性矩阵
    print(f"\n[5] Computing correlation matrix...")
    exprs = list(alpha_values.keys())
    n_alphas = len(exprs)
    corr_matrix = np.zeros((n_alphas, n_alphas))

    for i in range(n_alphas):
        for j in range(i+1, n_alphas):
            # 对齐长度
            vi = alpha_values[exprs[i]]
            vj = alpha_values[exprs[j]]
            n = min(len(vi), len(vj))
            mask = np.isfinite(vi[:n]) & np.isfinite(vj[:n])
            if mask.sum() > 100:
                corr, _ = stats.spearmanr(vi[:n][mask], vj[:n][mask])
                corr_matrix[i, j] = corr
                corr_matrix[j, i] = corr
            else:
                corr_matrix[i, j] = 0
                corr_matrix[j, i] = 0
        corr_matrix[i, i] = 1.0

    # 打印高相关对
    print("\n    High correlation pairs (|corr| > 0.3):")
    for i in range(n_alphas):
        for j in range(i+1, n_alphas):
            if abs(corr_matrix[i, j]) > 0.3:
                print(f"      {exprs[i][:40]:<40} <-> {exprs[j][:40]:<40} corr={corr_matrix[i,j]:+.3f}")

    # 6. 层次聚类
    print(f"\n[6] Hierarchical clustering (threshold={correlation_threshold})...")
    # 将相关性转换为距离
    dist_matrix = 1 - np.abs(corr_matrix)
    np.fill_diagonal(dist_matrix, 0)
    # 确保对称
    dist_matrix = (dist_matrix + dist_matrix.T) / 2

    # 层次聚类
    condensed = squareform(dist_matrix)
    Z = linkage(condensed, method='average')
    clusters = fcluster(Z, t=1-correlation_threshold, criterion='distance')

    # 7. 选择每个 cluster 的最佳代表
    print(f"\n[7] Selecting best representative from each cluster...")
    cluster_groups = {}
    for idx, cluster_id in enumerate(clusters):
        if cluster_id not in cluster_groups:
            cluster_groups[cluster_id] = []
        cluster_groups[cluster_id].append(exprs[idx])

    print(f"    Found {len(cluster_groups)} clusters")

    selected = []
    for cluster_id, members in sorted(cluster_groups.items()):
        # 选择 |Sharpe| 最高的作为代表
        best = max(members, key=lambda e: abs(alpha_meta[e]['sharpe']))
        selected.append(best)

        print(f"\n    Cluster {cluster_id} ({len(members)} alphas):")
        for m in members:
            meta = alpha_meta[m]
            marker = " ★" if m == best else "  "
            print(f"      {marker} {m[:55]:<55} IC={meta['ic']:+.4f} Sharpe={meta['sharpe']:.2f}")

    # 8. 输出结果
    print("\n" + "=" * 80)
    print("SELECTED ALPHAS (Independent)")
    print("=" * 80)
    print(f"Total validated: {len(validated)}")
    print(f"After clustering: {len(selected)}")
    print(f"Correlation threshold: {correlation_threshold}")

    print("\nSelected Alphas:")
    selected_meta = []
    for expr in selected:
        meta = alpha_meta[expr]
        print(f"  {expr[:55]:<55} IC={meta['ic']:+.4f} PF={meta['pf']:.2f} "
              f"Sharpe={meta['sharpe']:.2f} MDD={meta['mdd']:.1f}%")
        selected_meta.append({
            'expression': expr,
            'metrics': meta,
        })

    # 9. 保存报告
    ts_str = datetime.now().strftime('%Y%m%d_%H%M')
    report = {
        'timestamp': datetime.now().isoformat(),
        'correlation_threshold': correlation_threshold,
        'total_validated': len(validated),
        'clusters_found': len(cluster_groups),
        'selected_count': len(selected),
        'corr_matrix': corr_matrix.tolist(),
        'cluster_groups': {str(k): v for k, v in cluster_groups.items()},
        'selected': selected_meta,
    }
    report_path = REPORT_DIR / f'cluster_{ts_str}.json'
    with open(report_path, 'w') as f:
        json.dump(report, f, indent=2, default=str)
    print(f"\nReport: {report_path}")

    return selected_meta


if __name__ == '__main__':
    cluster_alphas(correlation_threshold=0.5)
