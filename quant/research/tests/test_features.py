"""
Feature IC Test — 快速版

只测试向量化 feature，跳过需要 for 循环的。
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import pandas as pd
import numpy as np
from scipy import stats
from query import load

print("Loading BTC 4H data...")
df = load('BTC', '4H')
df = df[df.index >= '2020-01-01'].copy()
close = df['close']
print(f"Data: {len(df)} bars")

# ============================================================
# 计算 features (全部向量化)
# ============================================================
features = pd.DataFrame(index=df.index)

# Trend persistence
for p in [6, 12, 24, 48, 96]:
    features[f'ret_{p}h'] = close.pct_change(p)

for lb in [24, 48]:
    ret = close.pct_change(lb)
    features[f'ret_{lb}h_z100'] = (ret - ret.rolling(100).mean()) / (ret.rolling(100).std() + 1e-10)

# Trend strength
features['trend_str_10_50'] = (close.rolling(10).mean() - close.rolling(50).mean()) / (close.rolling(50).mean() + 1e-10)
features['trend_str_20_100'] = (close.rolling(20).mean() - close.rolling(100).mean()) / (close.rolling(100).mean() + 1e-10)

# Volatility
log_ret = np.log(close / close.shift(1))
for p in [12, 24, 48]:
    features[f'realized_vol_{p}'] = log_ret.rolling(p).std() * np.sqrt(p)

features['vol_expansion_6_24'] = (log_ret.rolling(6).std() * np.sqrt(6)) / (log_ret.rolling(24).std() * np.sqrt(24) + 1e-10)
features['vol_expansion_12_48'] = (log_ret.rolling(12).std() * np.sqrt(12)) / (log_ret.rolling(48).std() * np.sqrt(48) + 1e-10)

# ATR percentile (vectorized via rank)
tr = pd.concat([df['high'] - df['low'], (df['high'] - close.shift(1)).abs(), (df['low'] - close.shift(1)).abs()], axis=1).max(axis=1)
atr14 = tr.rolling(14).mean()
features['atr_pct_14_100'] = atr14.rolling(100).rank(pct=True)
features['atr_pct_14_200'] = atr14.rolling(200).rank(pct=True)

# Momentum × Volatility interaction
features['mom_vol_24'] = close.pct_change(24) * log_ret.rolling(24).std()

print(f"Features: {len(features.columns)}")

# ============================================================
# Forward returns
# ============================================================
fwd_periods = [6, 12, 24, 48, 96]
fwd = pd.DataFrame(index=df.index)
for p in fwd_periods:
    fwd[f'fwd_{p}'] = close.pct_change(p).shift(-p)

# ============================================================
# IC Test
# ============================================================
print()
print("=" * 90)
print("  Feature IC Test Results")
print("=" * 90)
print(f"  {'Feature':<25} {'Fwd':>4} {'IC':>8} {'p-val':>8} {'ICIR':>8} {'Sig':>4} {'N':>6}")
print(f"  {'-'*80}")

results = []
for fname in features.columns:
    feat = features[fname]
    for p in fwd_periods:
        f = fwd[f'fwd_{p}']
        valid = pd.concat([feat, f], axis=1).dropna()
        if len(valid) < 50:
            continue
        x, y = valid.iloc[:, 0], valid.iloc[:, 1]
        if x.std() < 1e-10:
            continue
        ic, pv = stats.spearmanr(x, y)

        # ICIR (简化: 只算前后两半)
        half = len(valid) // 2
        ic1, _ = stats.spearmanr(x.iloc[:half], y.iloc[:half])
        ic2, _ = stats.spearmanr(x.iloc[half:], y.iloc[half:])
        ic_mean = (ic1 + ic2) / 2
        ic_std = abs(ic1 - ic2) / 2
        icir = ic_mean / (ic_std + 1e-10)

        sig = '***' if pv < 0.01 else ('**' if pv < 0.05 else ('*' if pv < 0.1 else ''))
        print(f"  {fname:<25} {p:>4} {ic:>8.4f} {pv:>8.4f} {icir:>8.3f} {sig:>4} {len(valid):>6}")
        results.append({'feature': fname, 'fwd': p, 'ic': ic, 'p': pv, 'icir': icir})

# 汇总
print(f"  {'-'*80}")
rdf = pd.DataFrame(results)
sig = rdf[rdf['p'] < 0.05]
print(f"  Total: {len(rdf)} tests, Significant (p<0.05): {len(sig)} ({len(sig)/len(rdf)*100:.0f}%)")

if not sig.empty:
    print()
    print("  Top significant features:")
    top = sig.sort_values('icir', ascending=False, key=abs).head(10)
    for _, r in top.iterrows():
        print(f"    {r['feature']} (fwd={r['fwd']}): IC={r['ic']:.4f}, ICIR={r['icir']:.3f}, p={r['p']:.4f}")

print("=" * 90)
print("\nDone.")
