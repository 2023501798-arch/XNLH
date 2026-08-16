"""
Random Baseline Test (置换检验)

对 ret_6h 做 1000 次随机置换，看真实 IC 是否显著高于随机分布。
如果真实 IC 落在随机分布之外 (p < 0.05)，说明不是随机现象。

用法:
    cd D:/XNLH/quant
    python research/tests/test_random_baseline.py
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import pandas as pd
import numpy as np
from scipy import stats
from query import load

N_PERMUTATIONS = 1000

print("Loading BTC 4H data...")
df = load('BTC', '4H')
df = df[df.index >= '2020-01-01'].copy()
close = df['close']

# 真实 feature: ret_6h
feature = close.pct_change(6)
fwd_ret = close.pct_change(6).shift(-6)

valid = pd.concat([feature, fwd_ret], axis=1).dropna()
x_real = valid.iloc[:, 0].values
y_real = valid.iloc[:, 1].values

# 真实 IC
real_ic, real_pv = stats.spearmanr(x_real, y_real)
print(f"Real IC: {real_ic:.4f}, p-value: {real_pv:.6f}, N={len(x_real)}")

# 置换检验: 打乱 feature，重新算 IC
print(f"\nRunning {N_PERMUTATIONS} permutations...")
np.random.seed(42)
random_ics = []
for _ in range(N_PERMUTATIONS):
    x_shuffled = np.random.permutation(x_real)
    ic, _ = stats.spearmanr(x_shuffled, y_real)
    random_ics.append(ic)

random_ics = np.array(random_ics)

# 统计
mean_r = np.mean(random_ics)
std_r = np.std(random_ics)
ci_low = np.percentile(random_ics, 2.5)
ci_high = np.percentile(random_ics, 97.5)

print()
print("=" * 60)
print("  Random Baseline Test (Permutation)")
print("=" * 60)
print(f"  Feature: ret_6h → fwd_6h")
print(f"  Real IC:        {real_ic:+.4f}")
print(f"  Random Mean:    {mean_r:+.4f}")
print(f"  Random Std:     {std_r:.4f}")
print(f"  95% CI:         [{ci_low:+.4f}, {ci_high:+.4f}]")
print()

# 判断
if real_ic < ci_low:
    print(f"  ✅ SIGNIFICANT: Real IC ({real_ic:+.4f}) < 95% CI lower ({ci_low:+.4f})")
    print(f"     This is NOT a random artifact.")
    perm_p = np.mean(random_ics <= real_ic)
    print(f"     Permutation p-value: {perm_p:.4f}")
elif real_ic > ci_high:
    print(f"  ✅ SIGNIFICANT: Real IC ({real_ic:+.4f}) > 95% CI upper ({ci_high:+.4f})")
    perm_p = np.mean(random_ics >= real_ic)
    print(f"     Permutation p-value: {perm_p:.4f}")
else:
    print(f"  ❌ NOT SIGNIFICANT: Real IC falls within 95% CI")
    print(f"     Cannot reject null hypothesis of no effect.")

# 分布图 (ASCII)
print()
print("  Distribution of Random ICs:")
print(f"  {'Range':<20} {'Count':>6} {'Bar'}")
buckets = [(-0.030, -0.025), (-0.025, -0.020), (-0.020, -0.015),
           (-0.015, -0.010), (-0.010, -0.005), (-0.005, 0.000),
           (0.000, 0.005), (0.005, 0.010), (0.010, 0.015),
           (0.015, 0.020), (0.020, 0.025), (0.025, 0.030)]
for lo, hi in buckets:
    count = np.sum((random_ics >= lo) & (random_ics < hi))
    bar = '#' * (count // 10)
    marker = ' <-- REAL' if lo <= real_ic < hi else ''
    print(f"  [{lo:+.3f}, {hi:+.3f})  {count:>6}  {bar}{marker}")

print()
print("=" * 60)
print("Done.")
