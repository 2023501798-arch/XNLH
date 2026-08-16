"""
Information Decay Test

测量 IC 随 forward period 衰减的速度。
IC 衰减越慢，alpha 持续性越强。

用法:
    cd D:/XNLH/quant
    python research/tests/test_decay.py
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import pandas as pd
import numpy as np
from scipy import stats
from query import load

FEATURES = ['ret_6h', 'ret_96h', 'trend_str_20_100', 'realized_vol_48', 'atr_pct_14_200']
FWD_PERIODS = [6, 12, 24, 48, 96, 192, 384]

def compute_features(df):
    close = df['close']
    log_ret = np.log(close / close.shift(1))
    tr = pd.concat([df['high'] - df['low'], (df['high'] - close.shift(1)).abs(), (df['low'] - close.shift(1)).abs()], axis=1).max(axis=1)
    f = pd.DataFrame(index=df.index)
    f['ret_6h'] = close.pct_change(6)
    f['ret_96h'] = close.pct_change(96)
    f['trend_str_20_100'] = (close.rolling(20).mean() - close.rolling(100).mean()) / (close.rolling(100).mean() + 1e-10)
    f['realized_vol_48'] = log_ret.rolling(48).std() * np.sqrt(48)
    f['atr_pct_14_200'] = tr.rolling(14).mean().rolling(200).rank(pct=True)
    return f

print("Loading BTC 4H data...")
df = load('BTC', '4H')
df = df[df.index >= '2020-01-01'].copy()
close = df['close']
features = compute_features(df)

print()
print("=" * 80)
print("  Information Decay Test (IC vs Forward Period)")
print("=" * 80)

# Header
header = f"  {'Feature':<25}"
for p in FWD_PERIODS:
    header += f" {p:>6}h"
print(header)
print(f"  {'-'*70}")

for feat_name in FEATURES:
    feat = features[feat_name]
    row = f"  {feat_name:<25}"
    for p in FWD_PERIODS:
        fwd_ret = close.pct_change(p).shift(-p)
        valid = pd.concat([feat, fwd_ret], axis=1).dropna()
        if len(valid) < 50:
            row += f" {'N/A':>7}"
            continue
        ic, pv = stats.spearmanr(valid.iloc[:, 0], valid.iloc[:, 1])
        sig = '*' if pv < 0.05 else ''
        row += f" {ic:>+6.3f}{sig}"
    print(row)

print(f"  {'-'*70}")
print("  * = p < 0.05")

print()
print("  Interpretation:")
print("  IC decays slowly → alpha persists longer → wider entry/exit window")
print("  IC decays quickly → alpha is fleeting → need precise timing")
print("=" * 80)
print("Done.")
