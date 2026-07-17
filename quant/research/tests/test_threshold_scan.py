"""
Hypothesis Surface Scan — ret_6h 均值回归

交易假设: 过去 6h 跌得足够多 → 未来存在统计性反弹

扫描:
  维度 A: 触发阈值 (ret_6h < -0.5% 到 -3.0%)
  维度 B: 持有时间 (1/2/3/6 根 4H bar = 4h/8h/12h/24h)

输出: 热力图 (平均收益, 胜率, Sharpe, t-stat, 样本数)
找"稳定平台" — 邻近阈值和持有期都表现一致的区域

用法:
    cd D:/XNLH/quant
    python research/tests/test_threshold_scan.py
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import pandas as pd
import numpy as np
from scipy import stats
from query import load

# 参数
THRESHOLDS = [-0.005, -0.010, -0.015, -0.020, -0.025, -0.030]
HOLD_BARS = [1, 2, 3, 6]  # 4H bars = 4h, 8h, 12h, 24h
THRESHOLD_LABELS = ['-0.5%', '-1.0%', '-1.5%', '-2.0%', '-2.5%', '-3.0%']
HOLD_LABELS = ['4h', '8h', '12h', '24h']

print("Loading BTC 4H data...")
df = load('BTC', '4H')
df = df[df.index >= '2020-01-01'].copy()
close = df['close'].values
n = len(close)
print(f"Data: {n} bars")

# 计算 ret_6h
ret_6h = pd.Series(close).pct_change(6).values

# 扫描
results = []
for ti, threshold in enumerate(THRESHOLDS):
    for hi, hold in enumerate(HOLD_BARS):
        returns = []
        for i in range(6, n - hold):
            if ret_6h[i] < threshold:
                # 买入价: 当前 bar 的 close
                entry = close[i]
                # 卖出价: hold 根 bar 后的 close
                exit_price = close[i + hold]
                ret = (exit_price / entry - 1) * 100  # 百分比
                returns.append(ret)

        if len(returns) < 10:
            results.append({
                'threshold': THRESHOLD_LABELS[ti],
                'hold': HOLD_LABELS[hi],
                'mean_ret': np.nan,
                'win_rate': np.nan,
                'sharpe': np.nan,
                't_stat': np.nan,
                'n': len(returns),
            })
            continue

        arr = np.array(returns)
        mean_ret = arr.mean()
        win_rate = (arr > 0).mean() * 100
        std = arr.std()
        sharpe = mean_ret / (std + 1e-10)
        t_stat = mean_ret / (std / np.sqrt(len(arr)) + 1e-10)

        results.append({
            'threshold': THRESHOLD_LABELS[ti],
            'hold': HOLD_LABELS[hi],
            'mean_ret': mean_ret,
            'win_rate': win_rate,
            'sharpe': sharpe,
            't_stat': t_stat,
            'n': len(returns),
        })

# 输出热力图
print()
print("=" * 90)
print("  Hypothesis Surface Scan: ret_6h Mean Reversion")
print("=" * 90)

# Mean Return 热力图
print()
print("  Mean Return (%):")
print(f"  {'Threshold':<12}", end='')
for label in HOLD_LABELS:
    print(f" {label:>8}", end='')
print()
print(f"  {'-'*50}")
for ti, tlabel in enumerate(THRESHOLD_LABELS):
    print(f"  {tlabel:<12}", end='')
    for hi in range(len(HOLD_BARS)):
        r = results[ti * len(HOLD_BARS) + hi]
        val = r['mean_ret']
        if np.isnan(val):
            print(f" {'N/A':>8}", end='')
        else:
            marker = '*' if abs(r['t_stat']) > 2.0 else ' '
            print(f" {val:>+7.2f}{marker}", end='')
    print()

# Win Rate 热力图
print()
print("  Win Rate (%):")
print(f"  {'Threshold':<12}", end='')
for label in HOLD_LABELS:
    print(f" {label:>8}", end='')
print()
print(f"  {'-'*50}")
for ti, tlabel in enumerate(THRESHOLD_LABELS):
    print(f"  {tlabel:<12}", end='')
    for hi in range(len(HOLD_BARS)):
        r = results[ti * len(HOLD_BARS) + hi]
        val = r['win_rate']
        if np.isnan(val):
            print(f" {'N/A':>8}", end='')
        else:
            print(f" {val:>7.1f}%", end='')
    print()

# t-stat 热力图
print()
print("  t-statistic (>2.0 = significant):")
print(f"  {'Threshold':<12}", end='')
for label in HOLD_LABELS:
    print(f" {label:>8}", end='')
print()
print(f"  {'-'*50}")
for ti, tlabel in enumerate(THRESHOLD_LABELS):
    print(f"  {tlabel:<12}", end='')
    for hi in range(len(HOLD_BARS)):
        r = results[ti * len(HOLD_BARS) + hi]
        val = r['t_stat']
        if np.isnan(val):
            print(f" {'N/A':>8}", end='')
        else:
            marker = '***' if abs(val) > 3.0 else ('**' if abs(val) > 2.5 else ('*' if abs(val) > 2.0 else ''))
            print(f" {val:>+7.2f}{marker}", end='')
    print()

# 样本数
print()
print("  Sample Count:")
print(f"  {'Threshold':<12}", end='')
for label in HOLD_LABELS:
    print(f" {label:>8}", end='')
print()
print(f"  {'-'*50}")
for ti, tlabel in enumerate(THRESHOLD_LABELS):
    print(f"  {tlabel:<12}", end='')
    for hi in range(len(HOLD_BARS)):
        r = results[ti * len(HOLD_BARS) + hi]
        print(f" {r['n']:>8}", end='')
    print()

# 稳定平台检测
print()
print("=" * 90)
print("  Stable Plateau Detection")
print("=" * 90)

stable = []
for ti in range(1, len(THRESHOLDS) - 1):  # 排除边界
    for hi in range(len(HOLD_BARS)):
        center = results[ti * len(HOLD_BARS) + hi]
        if np.isnan(center['t_stat']) or center['n'] < 20:
            continue
        if abs(center['t_stat']) < 2.0:
            continue

        # 检查邻近是否一致 (上下阈值 + 相邻持有期)
        neighbors = []
        for dt in [-1, 0, 1]:
            for dh in [-1, 0, 1]:
                ni, nh = ti + dt, hi + dh
                if 0 <= ni < len(THRESHOLDS) and 0 <= nh < len(HOLD_BARS):
                    nr = results[ni * len(HOLD_BARS) + nh]
                    if not np.isnan(nr['mean_ret']):
                        neighbors.append(nr['mean_ret'])

        if len(neighbors) >= 4:
            # 所有邻居同方向
            same_sign = all(np.sign(n) == np.sign(center['mean_ret']) for n in neighbors)
            if same_sign:
                stable.append({
                    'threshold': THRESHOLD_LABELS[ti],
                    'hold': HOLD_LABELS[hi],
                    'mean_ret': center['mean_ret'],
                    't_stat': center['t_stat'],
                    'win_rate': center['win_rate'],
                    'n': center['n'],
                })

if stable:
    print()
    print("  Found stable plateaus:")
    print(f"  {'Threshold':<12} {'Hold':<6} {'Mean Ret':>10} {'Win Rate':>10} {'t-stat':>8} {'N':>6}")
    print(f"  {'-'*55}")
    for s in stable:
        print(f"  {s['threshold']:<12} {s['hold']:<6} {s['mean_ret']:>+9.2f}% {s['win_rate']:>9.1f}% {s['t_stat']:>+7.2f} {s['n']:>6}")
    print()
    print("  ✅ These parameter regions show consistent mean reversion across neighbors.")
else:
    print()
    print("  ❌ No stable plateau found.")
    print("     Alpha exists (IC significant) but threshold/hold combinations are not robust.")
    print("     Consider: the signal may need filtering (volatility, trend direction, etc.)")

print()
print("=" * 90)
print("Done.")
