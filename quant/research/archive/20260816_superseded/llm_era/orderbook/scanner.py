"""
Orderbook IC Scanner
====================
Automatically calculates Information Coefficient for all features.
Run daily to track feature quality over time.

IC = correlation(feature, future_return)
Spearman rank correlation preferred (robust to outliers).

Usage:
    python research/orderbook/scanner.py
    python research/orderbook/scanner.py --symbol ETH/USDT:USDT
    python research/orderbook/scanner.py --horizons 1 3 6 12
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
import duckdb, pandas as pd, numpy as np
from scipy import stats
from research.orderbook.features import FEATURE_REGISTRY, compute_all

DB = 'D:/XNLH/data/market_data_server.duckdb'


def load_data():
    """Load ob_snapshots from DuckDB."""
    con = duckdb.connect(DB, read_only=True)
    df = con.execute("""
        SELECT * FROM ob_snapshots ORDER BY symbol, timestamp
    """).fetchdf()
    con.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    return df


def calc_ic(features, returns, method='spearman'):
    """Calculate IC between each feature and future return."""
    results = []
    for col in features.columns:
        if col in ('timestamp', 'symbol', 'last_price'):
            continue
        valid = features[col].notna() & returns.notna()
        if valid.sum() < 20:
            continue
        if method == 'spearman':
            ic, pval = stats.spearmanr(features[col][valid], returns[valid])
        else:
            ic, pval = stats.pearsonr(features[col][valid], returns[valid])
        results.append({
            'feature': col,
            'IC': round(ic, 4),
            'pval': round(pval, 4),
            'N': int(valid.sum()),
            'significant': pval < 0.05,
        })
    return pd.DataFrame(results).sort_values('IC', key=abs, ascending=False)


def calc_monotonicity(features, returns, n_bins=5):
    """
    Check monotonicity: does the feature have a monotonic relationship with returns?
    Returns score in [-1, 1]. |1| = perfect monotonic.
    """
    results = []
    for col in features.columns:
        if col in ('timestamp', 'symbol', 'last_price'):
            continue
        valid = features[col].notna() & returns.notna()
        if valid.sum() < 20:
            continue
        try:
            bins = pd.qcut(features[col][valid], n_bins, duplicates='drop')
            group_ret = returns[valid].groupby(bins).mean()
            if len(group_ret) < 3:
                continue
            mono, _ = stats.spearmanr(range(len(group_ret)), group_ret.values)
            results.append({
                'feature': col,
                'monotonicity': round(mono, 4),
                'n_bins': len(group_ret),
            })
        except:
            pass
    return pd.DataFrame(results).sort_values('monotonicity', key=abs, ascending=False)


def calc_directional(features, returns, threshold=0):
    """
    Directional IC: for features where sign matters.
    Positive IC = high feature value predicts positive return.
    """
    results = []
    for col in features.columns:
        if col in ('timestamp', 'symbol', 'last_price'):
            continue
        valid = features[col].notna() & returns.notna()
        if valid.sum() < 20:
            continue
        # Binary: feature > 0 vs feature < 0
        pos_mask = features[col][valid] > threshold
        neg_mask = features[col][valid] < -threshold
        if pos_mask.sum() < 5 or neg_mask.sum() < 5:
            continue
        pos_ret = returns[valid][pos_mask].mean()
        neg_ret = returns[valid][neg_mask].mean()
        spread = pos_ret - neg_ret
        results.append({
            'feature': col,
            'pos_ret': round(pos_ret, 6),
            'neg_ret': round(neg_ret, 6),
            'spread': round(spread, 6),
            'N_pos': int(pos_mask.sum()),
            'N_neg': int(neg_mask.sum()),
        })
    return pd.DataFrame(results).sort_values('spread', key=abs, ascending=False)


def run_scanner(symbol='BTC/USDT:USDT', horizons=[1, 3, 6]):
    """Run full IC scan for a symbol."""
    print('=' * 80)
    print('  Orderbook IC Scanner')
    print(f'  Symbol: {symbol}')
    print(f'  Horizons: {horizons} (snapshots ahead)')
    print('=' * 80)

    # Load data
    df = load_data()
    print(f'\n  Total rows: {len(df)}')
    for sym, cnt in df.groupby('symbol').size().items():
        print(f'    {sym}: {cnt} rows')

    # Compute features
    print('\n  Computing features...')
    feat = compute_all(df, target_symbol=symbol)
    print(f'  Features computed: {len([c for c in feat.columns if c not in ("timestamp","symbol","last_price")])}')

    # Calculate IC for each horizon
    for h in horizons:
        print(f'\n  {"="*60}')
        print(f'  Horizon: {h} snapshots (~{h*5}min)')
        print(f'  {"="*60}')

        # Future return
        feat[f'ret_{h}'] = feat['last_price'].pct_change(h).shift(-h)

        # IC
        ic_df = calc_ic(feat.drop(columns=[f'ret_{h}', 'timestamp', 'symbol', 'last_price']),
                        feat[f'ret_{h}'])

        print('\n  Top 15 by |IC|:')
        print('  {:<25} {:>8} {:>8} {:>6} {:>10}'.format('Feature', 'IC', 'pval', 'N', 'Significant'))
        print('  ' + '-' * 60)
        for _, r in ic_df.head(15).iterrows():
            sig = '***' if r['pval'] < 0.01 else '**' if r['pval'] < 0.05 else '*' if r['pval'] < 0.1 else ''
            print('  {:<25} {:>+7.4f} {:>7.4f} {:>6} {:>10}'.format(
                r['feature'], r['IC'], r['pval'], r['N'], sig))

        # Monotonicity
        mono_df = calc_monotonicity(
            feat.drop(columns=[f'ret_{h}', 'timestamp', 'symbol', 'last_price']),
            feat[f'ret_{h}'])

        print('\n  Top 10 by |Monotonicity|:')
        print('  {:<25} {:>12} {:>6}'.format('Feature', 'Monotonicity', 'Bins'))
        print('  ' + '-' * 45)
        for _, r in mono_df.head(10).iterrows():
            print('  {:<25} {:>+11.4f} {:>6}'.format(r['feature'], r['monotonicity'], r['n_bins']))

        # Directional
        dir_df = calc_directional(
            feat.drop(columns=[f'ret_{h}', 'timestamp', 'symbol', 'last_price']),
            feat[f'ret_{h}'])

        print('\n  Top 10 by |Spread|:')
        print('  {:<25} {:>10} {:>10} {:>10} {:>6} {:>6}'.format(
            'Feature', 'Pos_Ret', 'Neg_Ret', 'Spread', 'N_pos', 'N_neg'))
        print('  ' + '-' * 70)
        for _, r in dir_df.head(10).iterrows():
            print('  {:<25} {:>+9.4f}% {:>+9.4f}% {:>+9.4f}% {:>6} {:>6}'.format(
                r['feature'], r['pos_ret']*100, r['neg_ret']*100, r['spread']*100,
                r['N_pos'], r['N_neg']))

    # Category summary
    print('\n  ' + '=' * 60)
    print('  Feature Count by Category:')
    cats = {}
    for name, (cat, _) in FEATURE_REGISTRY.items():
        cats[cat] = cats.get(cat, 0) + 1
    for cat, cnt in sorted(cats.items()):
        print(f'    {cat}: {cnt}')

    print('\n' + '=' * 80)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--symbol', default='BTC/USDT:USDT')
    parser.add_argument('--horizons', nargs='+', type=int, default=[1, 3, 6])
    args = parser.parse_args()
    run_scanner(args.symbol, args.horizons)
