"""
Orderbook IC Scanner — Server Version
======================================
Reads from SQLite (server), outputs results to file.
Designed for daily cron/systemd timer.

Usage:
    python /opt/xnlh/quant/research/orderbook/scanner_server.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, '/opt/xnlh/quant')

import sqlite3
import pandas as pd
import numpy as np
from scipy import stats
from pathlib import Path
from datetime import datetime

DB_PATH = Path('/opt/xnlh/data/orderbook.db')
OUTPUT_DIR = Path('/opt/xnlh/data/ic_reports')
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Import features
from research.orderbook.features import FEATURE_REGISTRY, compute_all


def load_data():
    """Load from SQLite."""
    conn = sqlite3.connect(str(DB_PATH))
    df = pd.read_sql("SELECT * FROM snapshots ORDER BY symbol, timestamp", conn)
    conn.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'], format='ISO8601')
    return df


def calc_ic(features, returns, method='spearman'):
    results = []
    for col in features.columns:
        if col in ('timestamp', 'symbol', 'last_price'):
            continue
        valid = features[col].notna() & returns.notna()
        if valid.sum() < 20:
            continue
        try:
            ic, pval = stats.spearmanr(features[col][valid], returns[valid])
            if np.isnan(ic):
                continue
            results.append({
                'feature': col, 'IC': round(ic, 4), 'pval': round(pval, 4),
                'N': int(valid.sum()), 'significant': pval < 0.05,
            })
        except:
            pass
    return pd.DataFrame(results).sort_values('IC', key=abs, ascending=False)


def calc_monotonicity(features, returns, n_bins=5):
    results = []
    for col in features.columns:
        if col in ('timestamp', 'symbol', 'last_price'):
            continue
        valid = features[col].notna() & returns.notna()
        if valid.sum() < 20:
            continue
        try:
            bins = pd.qcut(features[col][valid], n_bins, duplicates='drop')
            group_ret = returns[valid].groupby(bins, observed=True).mean()
            if len(group_ret) < 3:
                continue
            mono, _ = stats.spearmanr(range(len(group_ret)), group_ret.values)
            if np.isnan(mono):
                continue
            results.append({'feature': col, 'monotonicity': round(mono, 4), 'n_bins': len(group_ret)})
        except:
            pass
    return pd.DataFrame(results).sort_values('monotonicity', key=abs, ascending=False)


def run_scanner(symbol='BTC/USDT:USDT', horizons=[1, 3, 6]):
    now = datetime.utcnow().strftime('%Y-%m-%d_%H%M')
    report = []
    report.append(f'Orderbook IC Report — {now} UTC')
    report.append(f'Symbol: {symbol}, Horizons: {horizons}')
    report.append('=' * 70)

    df = load_data()
    report.append(f'Total rows: {len(df)}')
    for sym, cnt in df.groupby('symbol').size().items():
        report.append(f'  {sym}: {cnt}')

    feat = compute_all(df, target_symbol=symbol)
    n_feat = len([c for c in feat.columns if c not in ('timestamp', 'symbol', 'last_price')])
    report.append(f'Features: {n_feat}')

    for h in horizons:
        report.append(f'\n{"="*60}')
        report.append(f'Horizon: {h} (~{h*5}min)')
        report.append(f'{"="*60}')

        feat[f'ret_{h}'] = feat['last_price'].pct_change(h).shift(-h)
        drop_cols = [f'ret_{h}', 'timestamp', 'symbol', 'last_price']
        feat_cols = [c for c in feat.columns if c not in drop_cols]

        ic_df = calc_ic(feat[feat_cols], feat[f'ret_{h}'])
        report.append(f'\nTop 10 by |IC|:')
        report.append(f'  {"Feature":<25} {"IC":>8} {"pval":>8} {"N":>6} {"Sig":>6}')
        report.append(f'  {"-"*55}')
        for _, r in ic_df.head(10).iterrows():
            sig = '***' if r['pval'] < 0.01 else '**' if r['pval'] < 0.05 else '*' if r['pval'] < 0.1 else ''
            report.append(f'  {r["feature"]:<25} {r["IC"]:>+7.4f} {r["pval"]:>7.4f} {r["N"]:>6} {sig:>6}')

        mono_df = calc_monotonicity(feat[feat_cols], feat[f'ret_{h}'])
        report.append(f'\nTop 5 by |Monotonicity|:')
        report.append(f'  {"Feature":<25} {"Mono":>10} {"Bins":>6}')
        report.append(f'  {"-"*43}')
        for _, r in mono_df.head(5).iterrows():
            report.append(f'  {r["feature"]:<25} {r["monotonicity"]:>+9.4f} {r["n_bins"]:>6}')

    report.append(f'\n{"="*70}')
    report.append(f'Feature categories: static={sum(1 for _,(c,_) in FEATURE_REGISTRY.items() if c=="static")}, delta={sum(1 for _,(c,_) in FEATURE_REGISTRY.items() if c=="delta")}, event={sum(1 for _,(c,_) in FEATURE_REGISTRY.items() if c=="event")}, time={sum(1 for _,(c,_) in FEATURE_REGISTRY.items() if c=="time")}')

    text = '\n'.join(report)
    out_path = OUTPUT_DIR / f'ic_report_{now}.txt'
    out_path.write_text(text, encoding='utf-8')
    print(text)
    print(f'\nSaved to {out_path}')


if __name__ == '__main__':
    run_scanner()
