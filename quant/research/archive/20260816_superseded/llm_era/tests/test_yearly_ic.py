"""
Yearly IC Stability Test

检查 feature 的 IC 是否跨年份稳定。
如果某年 IC 很高但其他年份很低或反向，说明不稳定。

用法:
    cd D:/XNLH/quant
    python research/tests/test_yearly_ic.py
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import pandas as pd
import numpy as np
from scipy import stats
from query import load

# 关键 feature + forward period 组合 (从 IC 测试中筛选)
FEATURES_TO_TEST = {
    'ret_6h': 6,
    'ret_96h': 96,
    'trend_str_20_100': 96,
    'realized_vol_48': 96,
    'atr_pct_14_200': 48,
}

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
years = sorted(df.index.year.unique())

print()
print("=" * 80)
print("  Yearly IC Stability Test")
print("=" * 80)

for feat_name, fwd_period in FEATURES_TO_TEST.items():
    feat = features[feat_name]
    fwd_ret = close.pct_change(fwd_period).shift(-fwd_period)

    print(f"\n  {feat_name} (fwd={fwd_period}h)")
    print(f"  {'Year':<6} {'IC':>8} {'p-val':>8} {'N':>6} {'Stable':>8}")
    print(f"  {'-'*40}")

    yearly_ics = []
    for year in years:
        mask = df.index.year == year
        x = feat[mask]
        y = fwd_ret[mask]
        valid = pd.concat([x, y], axis=1).dropna()
        if len(valid) < 30:
            continue
        ic, pv = stats.spearmanr(valid.iloc[:, 0], valid.iloc[:, 1])
        sig = '***' if pv < 0.01 else ('**' if pv < 0.05 else ('*' if pv < 0.1 else ''))
        direction = '+' if ic > 0 else '-'
        print(f"  {year:<6} {ic:>8.4f} {pv:>8.4f} {len(valid):>6} {direction:>3} {sig}")
        yearly_ics.append(ic)

    if yearly_ics:
        mean_ic = np.mean(yearly_ics)
        std_ic = np.std(yearly_ics)
        same_sign = sum(1 for ic in yearly_ics if np.sign(ic) == np.sign(mean_ic))
        stability = same_sign / len(yearly_ics)
        print(f"  {'-'*40}")
        print(f"  Mean IC: {mean_ic:.4f}  Std: {std_ic:.4f}  "
              f"Same-sign: {same_sign}/{len(yearly_ics)} ({stability*100:.0f}%)")
        if stability >= 0.8:
            print(f"  ✅ STABLE: IC direction consistent across years")
        elif stability >= 0.6:
            print(f"  ⚠️ WEAK: IC direction mostly consistent but not reliable")
        else:
            print(f"  ❌ UNSTABLE: IC direction inconsistent across years")

print("\n" + "=" * 80)
print("Done.")
