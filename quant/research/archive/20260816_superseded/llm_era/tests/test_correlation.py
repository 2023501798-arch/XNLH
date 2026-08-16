"""
Feature Correlation Matrix

检查 feature 之间的相关性，避免重复 alpha。
如果两个 feature 高度相关 (>0.7)，它们描述的是同一件事。

用法:
    cd D:/XNLH/quant
    python research/tests/test_correlation.py
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import pandas as pd
import numpy as np
from query import load

print("Loading BTC 4H data...")
df = load('BTC', '4H')
df = df[df.index >= '2020-01-01'].copy()
close = df['close']
log_ret = np.log(close / close.shift(1))
tr = pd.concat([df['high'] - df['low'], (df['high'] - close.shift(1)).abs(), (df['low'] - close.shift(1)).abs()], axis=1).max(axis=1)

def _rsi(close, period):
    delta = close.diff()
    gain = delta.where(delta > 0, 0).rolling(period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(period).mean()
    rs = gain / (loss + 1e-10)
    return 100 - (100 / (1 + rs))

# 构建 feature matrix
features = pd.DataFrame(index=df.index)
features['ret_6h'] = close.pct_change(6)
features['ret_12h'] = close.pct_change(12)
features['ret_24h'] = close.pct_change(24)
features['ret_48h'] = close.pct_change(48)
features['ret_96h'] = close.pct_change(96)
features['trend_10_50'] = (close.rolling(10).mean() - close.rolling(50).mean()) / (close.rolling(50).mean() + 1e-10)
features['trend_20_100'] = (close.rolling(20).mean() - close.rolling(100).mean()) / (close.rolling(100).mean() + 1e-10)
features['rsi_14'] = _rsi(close, 14)
features['vol_12'] = log_ret.rolling(12).std() * np.sqrt(12)
features['vol_24'] = log_ret.rolling(24).std() * np.sqrt(24)
features['vol_48'] = log_ret.rolling(48).std() * np.sqrt(48)
features['atr_pct'] = tr.rolling(14).mean().rolling(200).rank(pct=True)
features['vol_expansion'] = (log_ret.rolling(6).std() * np.sqrt(6)) / (log_ret.rolling(24).std() * np.sqrt(24) + 1e-10)

# Drop NaN
features = features.dropna()
print(f"Features: {len(features.columns)}, Samples: {len(features)}")

# Correlation matrix
print()
print("=" * 80)
print("  Feature Correlation Matrix (Spearman)")
print("=" * 80)

cols = features.columns
n = len(cols)

# Header
header = f"  {'':>15}"
for c in cols:
    header += f" {c[:8]:>8}"
print(header)
print(f"  {'-' * (15 + 9 * n)}")

# Matrix
corr_matrix = features.corr(method='spearman')
for i, c1 in enumerate(cols):
    row = f"  {c1:>15}"
    for j, c2 in enumerate(cols):
        val = corr_matrix.loc[c1, c2]
        if i == j:
            row += f" {'1.000':>8}"
        else:
            marker = '*' if abs(val) > 0.7 else ' '
            row += f" {val:>+7.3f}{marker}"
    print(row)

print(f"  {'-' * (15 + 9 * n)}")
print("  * = |correlation| > 0.7 (high, likely same alpha)")

# High correlation pairs
print()
print("  High Correlation Pairs (|r| > 0.7):")
found = False
for i, c1 in enumerate(cols):
    for j, c2 in enumerate(cols):
        if i < j:
            val = corr_matrix.loc[c1, c2]
            if abs(val) > 0.7:
                print(f"    {c1} <-> {c2}: {val:+.3f}")
                found = True
if not found:
    print("    None found")

print()
print("=" * 80)
print("Done.")
