"""
Protocol Layer 1: IC Test for ob_bid_surge_long
================================================
测试 depth_surge_bid 在所有标的上的 IC。
使用 Feature Store 的 compute_orderbook_features 函数。
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant/backtest')
sys.path.insert(0, 'D:/XNLH/quant')
import ob_signals
ob_signals.DB_PATH = '/opt/xnlh/data/orderbook.db'

from ob_signals import load_orderbook, split_by_symbol
import pandas as pd
import numpy as np
from scipy import stats


def compute_depth_surge_bid(df_sym):
    """Compute depth_surge_bid feature: bid_wall > 2x rolling 30 mean."""
    depth_bid = df_sym['bid_wall_20']
    rolling_mean = depth_bid.rolling(30, min_periods=5).mean()
    return (depth_bid / (rolling_mean + 1e-10) > 2.0).astype(int)

print('=' * 65)
print('  Protocol Layer 1: IC Test — ob_bid_surge_long')
print('  Feature: depth_surge_bid (bid_wall > 2x rolling 30 mean)')
print('=' * 65)

# Load all data
df = load_orderbook()
coins = split_by_symbol(df)
print(f'Data: {len(df)} rows, {df["symbol"].nunique()} symbols')
print(f'Range: {df["timestamp"].min()} ~ {df["timestamp"].max()}\n')

# Horizons to test
horizons = {'10s': 1, '30s': 3, '1min': 6, '5min': 30}

# === Per-symbol IC ===
print('--- Per-Symbol IC (depth_surge_bid) ---')
print(f'{"Symbol":14s} {"10s IC":>8s} {"30s IC":>8s} {"1min IC":>8s} {"5min IC":>8s}')
print('-' * 52)

all_symbol_results = {}
for sym, df_sym in coins.items():
    if len(df_sym) < 100:
        continue

    feat_sig = compute_depth_surge_bid(df_sym)
    sym_results = {}

    for label, fwd_rows in horizons.items():
        fwd_ret = df_sym['last_price'].pct_change(fwd_rows).shift(-fwd_rows)
        valid = pd.DataFrame({'fwd': fwd_ret, 'sig': feat_sig.values}, index=df_sym.index).dropna()
        if len(valid) < 20:
            sym_results[label] = None
            continue

        from scipy import stats
        ic, pval = stats.spearmanr(valid['sig'], valid['fwd'])
        sym_results[label] = {'ic': ic, 'pval': pval, 'n': len(valid)}

    all_symbol_results[sym] = sym_results
    short_sym = sym.replace('/USDT:USDT', '')
    row = f'  {short_sym:12s}'
    for label in horizons:
        r = sym_results.get(label)
        if r and not np.isnan(r['ic']):
            sig = '***' if r['pval'] < 0.01 else '**' if r['pval'] < 0.05 else '*' if r['pval'] < 0.1 else ''
            row += f' {r["ic"]:>+6.3f}{sig:>3s}'
        else:
            row += f' {"N/A":>9s}'
    print(row)

# === Aggregate IC ===
print(f'\n--- Aggregate IC (pooled all symbols) ---')
for label, fwd_rows in horizons.items():
    all_ic = []
    for sym, df_sym in coins.items():
        if len(df_sym) < 100:
            continue
        feat_sig = compute_depth_surge_bid(df_sym)
        fwd_ret = df_sym['last_price'].pct_change(fwd_rows).shift(-fwd_rows)
        valid = pd.DataFrame({'fwd': fwd_ret, 'sig': feat_sig.values}, index=df_sym.index).dropna()
        if len(valid) < 20:
            continue
        from scipy import stats
        ic, pval = stats.spearmanr(valid['sig'], valid['fwd'])
        if not np.isnan(ic):
            all_ic.append(ic)

    if all_ic:
        mean_ic = np.mean(all_ic)
        std_ic = np.std(all_ic)
        ir = mean_ic / (std_ic + 1e-10)
        print(f'  {label:6s}: mean IC={mean_ic:>+.4f} | std={std_ic:.4f} | IR={ir:.2f} | symbols={len(all_ic)}')

# === Signal frequency ===
print(f'\n--- Signal Frequency ---')
for sym, df_sym in coins.items():
    if len(df_sym) < 100:
        continue
    feat_sig = compute_depth_surge_bid(df_sym)
    sig_count = feat_sig.sum()
    sig_pct = sig_count / len(feat_sig) * 100
    short_sym = sym.replace('/USDT:USDT', '')
    print(f'  {short_sym:12s}: {int(sig_count):4d} signals ({sig_pct:.1f}%)')

# === Event direction check ===
print(f'\n--- Event Direction: Does depth_surge_bid predict UP? ---')
for label, fwd_rows in {'30s': 3, '1min': 6}.items():
    surge_rets = []
    no_surge_rets = []
    for sym, df_sym in coins.items():
        if len(df_sym) < 100:
            continue
        feat_sig = compute_depth_surge_bid(df_sym)
        fwd_ret = df_sym['last_price'].pct_change(fwd_rows).shift(-fwd_rows)
        valid = pd.DataFrame({'fwd': fwd_ret, 'sig': feat_sig.values}, index=df_sym.index).dropna()
        surge_rets.extend(valid[valid['sig'] == 1]['fwd'].tolist())
        no_surge_rets.extend(valid[valid['sig'] == 0]['fwd'].tolist())

    if surge_rets and no_surge_rets:
        surge_mean = np.mean(surge_rets) * 100
        no_surge_mean = np.mean(no_surge_rets) * 100
        wr = np.mean([r > 0 for r in surge_rets]) * 100
        print(f'  {label:6s}: surge avg={surge_mean:>+.4f}% (WR={wr:.0f}%) | no_surge avg={no_surge_mean:>+.4f}% | diff={surge_mean-no_surge_mean:>+.4f}%')
