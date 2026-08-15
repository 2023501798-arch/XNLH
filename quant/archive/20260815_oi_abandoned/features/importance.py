"""
Feature Importance Lab
======================
自动回答：到底哪个Feature有贡献？

方法:
1. IC (Information Coefficient) — 特征与未来收益的相关性
2. Feature Correlation — 特征之间的相关性（去重）
3. Permutation Importance — 随机打乱特征看预测力下降
4. SHAP-like — 每个特征对单次预测的贡献

用法:
    python features/importance.py --scan           # 全量扫描
    python features/importance.py --top 20         # Top 20特征
    python features/importance.py --corr           # 相关性矩阵
    python features/importance.py --feature ret_6h # 单特征详情
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np
from scipy import stats
from datetime import datetime
from pathlib import Path

DB_FEATURE = 'D:/XNLH/data/features.db'
DB_RAW = 'D:/XNLH/data/market_data_server.duckdb'
REPORT_PATH = Path('D:/XNLH/quant/features/IMPORTANCE_REPORT.md')


def load_features_and_returns(symbol='BTC-USDT-SWAP', forward=6):
    """Load features and compute forward returns."""
    conn = sqlite3.connect(DB_FEATURE)
    df = pd.read_sql(f"SELECT * FROM features_1h WHERE symbol='{symbol}' ORDER BY ts", conn)
    conn.close()

    # Get raw close prices for forward return
    import duckdb
    con = duckdb.connect(DB_RAW, read_only=True)
    close_df = con.execute(
        f"SELECT ts, close FROM klines WHERE inst_id='{symbol}' AND bar='1H' ORDER BY ts"
    ).fetchdf()
    con.close()

    df['ts'] = pd.to_datetime(df['ts'])
    close_df['ts'] = pd.to_datetime(close_df['ts'])
    df = df.merge(close_df, on='ts', how='left')
    df['fwd_ret'] = df['close'].pct_change(forward).shift(-forward)

    # Drop non-feature columns
    feature_cols = [c for c in df.columns if c not in ('ts', 'symbol', 'close', 'fwd_ret')]
    return df, feature_cols


def calc_ic_all(df, feature_cols, forward=6):
    """Calculate IC for all features against forward returns."""
    results = []
    valid = df[['fwd_ret'] + feature_cols].dropna()

    for col in feature_cols:
        if valid[col].std() == 0:
            continue
        ic, pval = stats.spearmanr(valid[col], valid['fwd_ret'])
        if np.isnan(ic):
            continue

        # Monotonicity: split into 5 bins, check if returns are monotonic
        try:
            bins = pd.qcut(valid[col], 5, duplicates='drop')
            group_ret = valid['fwd_ret'].groupby(bins, observed=True).mean()
            if len(group_ret) >= 3:
                mono, _ = stats.spearmanr(range(len(group_ret)), group_ret.values)
            else:
                mono = 0
        except:
            mono = 0

        # Directional: high vs low
        median = valid[col].median()
        high_ret = valid.loc[valid[col] > median, 'fwd_ret'].mean()
        low_ret = valid.loc[valid[col] <= median, 'fwd_ret'].mean()
        spread = high_ret - low_ret

        results.append({
            'feature': col,
            'ic': round(ic, 4),
            'pval': round(pval, 4),
            'mono': round(mono, 4),
            'spread': round(spread * 100, 4),
            'n': len(valid),
            'mean': round(valid[col].mean(), 4),
            'std': round(valid[col].std(), 4),
        })

    return pd.DataFrame(results).sort_values('ic', key=abs, ascending=False)


def calc_correlation_matrix(df, feature_cols, top_n=20):
    """Calculate correlation matrix for top features."""
    valid = df[feature_cols].dropna()
    # Only use features with variance
    valid = valid.loc[:, valid.std() > 0]
    corr = valid.corr(method='spearman')
    return corr


def find_redundant_features(corr_matrix, threshold=0.8):
    """Find highly correlated feature pairs (redundant)."""
    redundant = []
    cols = corr_matrix.columns
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            if abs(corr_matrix.iloc[i, j]) > threshold:
                redundant.append({
                    'feature_1': cols[i],
                    'feature_2': cols[j],
                    'correlation': round(corr_matrix.iloc[i, j], 4),
                })
    return pd.DataFrame(redundant).sort_values('correlation', key=abs, ascending=False)


def calc_permutation_importance(df, feature_cols, n_repeats=5, forward=6):
    """
    Permutation importance: shuffle each feature, measure IC drop.
    Features whose shuffling causes biggest IC drop are most important.
    """
    valid = df[['fwd_ret'] + feature_cols].dropna()
    if len(valid) < 100:
        return pd.DataFrame()

    results = []
    rng = np.random.default_rng(42)

    # Baseline: IC of each feature
    base_ics = {}
    for col in feature_cols:
        if valid[col].std() == 0:
            continue
        ic, _ = stats.spearmanr(valid[col], valid['fwd_ret'])
        if not np.isnan(ic):
            base_ics[col] = abs(ic)

    # Permute each feature and measure IC change
    for col in feature_cols:
        if col not in base_ics:
            continue

        ics_permuted = []
        for _ in range(n_repeats):
            shuffled = valid[col].copy()
            rng.shuffle(shuffled.values)
            ic, _ = stats.spearmanr(shuffled, valid['fwd_ret'])
            if not np.isnan(ic):
                ics_permuted.append(abs(ic))

        if ics_permuted:
            avg_perm_ic = np.mean(ics_permuted)
            importance = base_ics[col] - avg_perm_ic
            results.append({
                'feature': col,
                'base_ic': round(base_ics[col], 4),
                'permuted_ic': round(avg_perm_ic, 4),
                'importance': round(importance, 4),
            })

    return pd.DataFrame(results).sort_values('importance', ascending=False)


def run_scan(symbol='BTC-USDT-SWAP', forward=6):
    """Full feature importance scan."""
    print('=' * 70)
    print('  Feature Importance Lab')
    print(f'  Symbol: {symbol}, Forward: {forward}h')
    print('=' * 70)

    df, feature_cols = load_features_and_returns(symbol, forward)
    print(f'\n  Features: {len(feature_cols)}')
    print(f'  Samples: {len(df.dropna(subset=["fwd_ret"]))}')

    # 1. IC Analysis
    print('\n  [1/3] IC Analysis...')
    ic_df = calc_ic_all(df, feature_cols, forward)
    print(f'\n  Top 20 by |IC|:')
    print(f'  {"Feature":<25} {"IC":>8} {"pval":>8} {"Mono":>6} {"Spread%":>8}')
    print(f'  {"-"*58}')
    for _, r in ic_df.head(20).iterrows():
        sig = '***' if r['pval'] < 0.01 else '**' if r['pval'] < 0.05 else '*' if r['pval'] < 0.1 else ''
        print(f'  {r["feature"]:<25} {r["ic"]:>+7.4f} {r["pval"]:>7.4f} {r["mono"]:>+5.2f} {r["spread"]:>+7.2f}% {sig}')

    # 2. Correlation
    print('\n  [2/3] Correlation Analysis...')
    corr = calc_correlation_matrix(df, feature_cols)
    redundant = find_redundant_features(corr, threshold=0.7)
    if len(redundant) > 0:
        print(f'  Redundant pairs (corr > 0.7): {len(redundant)}')
        for _, r in redundant.head(10).iterrows():
            print(f'    {r["feature_1"]} <-> {r["feature_2"]}: {r["correlation"]:+.3f}')
    else:
        print('  No redundant pairs found')

    # 3. Permutation Importance
    print('\n  [3/3] Permutation Importance...')
    perm_df = calc_permutation_importance(df, feature_cols, n_repeats=3, forward=forward)
    if len(perm_df) > 0:
        print(f'\n  Top 15 by Permutation Importance:')
        print(f'  {"Feature":<25} {"Base IC":>8} {"Permuted":>8} {"Importance":>10}')
        print(f'  {"-"*55}')
        for _, r in perm_df.head(15).iterrows():
            print(f'  {r["feature"]:<25} {r["base_ic"]:>7.4f} {r["permuted_ic"]:>7.4f} {r["importance"]:>+9.4f}')

    # Generate report
    report = generate_report(ic_df, redundant, perm_df, symbol, forward, len(df))
    REPORT_PATH.write_text(report, encoding='utf-8')
    print(f'\n  Report: {REPORT_PATH}')

    return ic_df, redundant, perm_df


def generate_report(ic_df, redundant, perm_df, symbol, forward, n_samples):
    now = datetime.now()
    lines = [
        '# Feature Importance Report',
        '',
        f'**{now.strftime("%Y-%m-%d %H:%M")}**',
        f'Symbol: {symbol} | Forward: {forward}h | Samples: {n_samples}',
        '',
        '## Top Features by IC',
        '',
        '| Rank | Feature | IC | p-value | Monotonicity | Spread% |',
        '|------|---------|-----|---------|-------------|---------|',
    ]
    for i, (_, r) in enumerate(ic_df.head(20).iterrows(), 1):
        sig = '***' if r['pval'] < 0.01 else '**' if r['pval'] < 0.05 else ''
        lines.append(f'| {i} | {r["feature"]} | {r["ic"]:+.4f} | {r["pval"]:.4f} {sig} | {r["mono"]:+.2f} | {r["spread"]:+.2f}% |')

    if len(redundant) > 0:
        lines.extend(['', '## Redundant Features (corr > 0.7)', ''])
        lines.append('| Feature 1 | Feature 2 | Correlation |')
        lines.append('|-----------|-----------|-------------|')
        for _, r in redundant.head(10).iterrows():
            lines.append(f'| {r["feature_1"]} | {r["feature_2"]} | {r["correlation"]:+.3f} |')

    if len(perm_df) > 0:
        lines.extend(['', '## Permutation Importance', ''])
        lines.append('| Feature | Base IC | Permuted IC | Importance |')
        lines.append('|---------|---------|-------------|------------|')
        for _, r in perm_df.head(15).iterrows():
            lines.append(f'| {r["feature"]} | {r["base_ic"]:.4f} | {r["permuted_ic"]:.4f} | {r["importance"]:+.4f} |')

    lines.extend(['', '*Auto-generated by Feature Importance Lab*'])
    return '\n'.join(lines)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--scan', action='store_true')
    parser.add_argument('--symbol', default='BTC-USDT-SWAP')
    parser.add_argument('--forward', type=int, default=6)
    parser.add_argument('--feature', metavar='NAME')
    parser.add_argument('--corr', action='store_true')
    args = parser.parse_args()

    if args.scan:
        run_scan(args.symbol, args.forward)
    elif args.feature:
        df, feature_cols = load_features_and_returns(args.symbol)
        if args.feature in feature_cols:
            ic_df = calc_ic_all(df, [args.feature])
            print(ic_df.to_string(index=False))
        else:
            print(f'Feature not found: {args.feature}')
    elif args.corr:
        df, feature_cols = load_features_and_returns(args.symbol)
        corr = calc_correlation_matrix(df, feature_cols)
        redundant = find_redundant_features(corr)
        print(redundant.to_string(index=False))
    else:
        parser.print_help()
