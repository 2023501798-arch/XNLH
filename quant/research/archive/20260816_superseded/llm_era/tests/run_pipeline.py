"""
Alpha Research Pipeline Runner

对一个新因子自动执行 Layer 3 的全部统计测试。
输出 PASS/FAIL 判断。

用法:
    cd D:/XNLH/quant
    python research/tests/run_pipeline.py --feature ret_6h --fwd 6 --threshold -0.03 --hold 5

    或自定义 feature 函数:
    python research/tests/run_pipeline.py --module research.features.trend_persistence --func rolling_return --kwargs '{"period": 6}' --fwd 6
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import argparse
import json
import importlib
import pandas as pd
import numpy as np
from scipy import stats
from query import load

# ============================================================
# 测试函数
# ============================================================

def test_ic(feature, fwd_ret, min_samples=50):
    """IC 测试"""
    valid = pd.concat([feature, fwd_ret], axis=1).dropna()
    if len(valid) < min_samples:
        return None
    x, y = valid.iloc[:, 0], valid.iloc[:, 1]
    if x.std() < 1e-10:
        return None
    ic, pv = stats.spearmanr(x, y)
    return {'ic': ic, 'p_value': pv, 'n': len(valid)}


def test_yearly_stability(feature, fwd_ret, df_index, min_years=5):
    """年度稳定性测试"""
    valid = pd.concat([feature, fwd_ret], axis=1).dropna()
    if len(valid) < 100:
        return None
    # 用 valid 的 index 对应的年份
    valid_years = pd.Series(valid.index).apply(lambda x: x.year if hasattr(x, 'year') else pd.Timestamp(x).year)
    years = sorted(valid_years.unique())
    yearly_ics = []
    for year in years:
        mask = valid_years.values == year
        subset = valid[mask]
        if len(subset) < 30:
            continue
        ic, _ = stats.spearmanr(subset.iloc[:, 0], subset.iloc[:, 1])
        yearly_ics.append(ic)
    if len(yearly_ics) < min_years:
        return None
    mean_ic = np.mean(yearly_ics)
    same_sign = sum(1 for ic in yearly_ics if np.sign(ic) == np.sign(mean_ic))
    return {
        'mean_ic': mean_ic,
        'stability': same_sign / len(yearly_ics),
        'years': len(yearly_ics),
        'yearly_ics': yearly_ics,
    }


def test_random_baseline(feature, fwd_ret, n_perm=1000):
    """置换检验"""
    valid = pd.concat([feature, fwd_ret], axis=1).dropna()
    if len(valid) < 50:
        return None
    x_real = valid.iloc[:, 0].values
    y_real = valid.iloc[:, 1].values
    real_ic, _ = stats.spearmanr(x_real, y_real)

    np.random.seed(42)
    random_ics = []
    for _ in range(n_perm):
        x_shuffled = np.random.permutation(x_real)
        ic, _ = stats.spearmanr(x_shuffled, y_real)
        random_ics.append(ic)
    random_ics = np.array(random_ics)

    ci_low = np.percentile(random_ics, 2.5)
    ci_high = np.percentile(random_ics, 97.5)
    perm_p = np.mean(random_ics <= real_ic) if real_ic < 0 else np.mean(random_ics >= real_ic)

    return {
        'real_ic': real_ic,
        'ci_low': ci_low,
        'ci_high': ci_high,
        'perm_p': perm_p,
        'significant': real_ic < ci_low or real_ic > ci_high,
    }


def test_correlation(feature, existing_features):
    """与已有因子的相关性"""
    valid = pd.concat([feature] + [existing_features[c] for c in existing_features.columns], axis=1).dropna()
    if len(valid) < 50:
        return {}
    correlations = {}
    for col in existing_features.columns:
        r, _ = stats.spearmanr(valid.iloc[:, 0], valid[col])
        correlations[col] = round(r, 4)
    return correlations


def test_stable_plateau(close, feature, thresholds, holds, cost=0.00155):
    """稳定平台检测"""
    results = []
    for thresh in thresholds:
        for hold in holds:
            rets = []
            vals = feature.values
            cl = close.values
            for i in range(len(vals) - hold):
                if not np.isnan(vals[i]) and vals[i] < thresh:
                    entry = cl[i]
                    exit_p = cl[i + hold]
                    net = (exit_p / entry - 1) - cost
                    rets.append(net * 100)
            if len(rets) < 20:
                continue
            arr = np.array(rets)
            t_stat = arr.mean() / (arr.std() / np.sqrt(len(arr)) + 1e-10)
            results.append({
                'threshold': thresh,
                'hold': hold,
                'mean_ret': arr.mean(),
                'win_rate': (arr > 0).mean() * 100,
                't_stat': t_stat,
                'n': len(arr),
            })

    # 检测稳定平台
    stable = []
    for r in results:
        if abs(r['t_stat']) < 2.0:
            continue
        # 检查邻近
        neighbors = []
        for r2 in results:
            if abs(r2['threshold'] - r['threshold']) <= 0.004 and abs(r2['hold'] - r['hold']) <= 1:
                neighbors.append(r2['mean_ret'])
        if len(neighbors) >= 3 and all(np.sign(n) == np.sign(r['mean_ret']) for n in neighbors):
            stable.append(r)

    return {'results': results, 'stable': stable}


# ============================================================
# Pipeline Runner
# ============================================================

def run_pipeline(feature_name, feature_series, close, df_index,
                 fwd_period=6, thresholds=None, holds=None,
                 existing_features=None):
    """运行完整 pipeline"""

    fwd_ret = close.pct_change(fwd_period).shift(-fwd_period)

    print()
    print("=" * 70)
    print(f"  Alpha Pipeline: {feature_name}")
    print(f"  Forward Period: {fwd_period} bars ({fwd_period * 4}h)")
    print("=" * 70)

    results = {}
    all_pass = True

    # --- Test 1: IC ---
    print("\n  [1/5] IC Test...")
    ic_result = test_ic(feature_series, fwd_ret)
    if ic_result:
        ic_pass = ic_result['p_value'] < 0.05
        results['ic'] = ic_result
        status = "✅ PASS" if ic_pass else "❌ FAIL"
        print(f"    IC: {ic_result['ic']:+.4f}, p={ic_result['p_value']:.6f}, N={ic_result['n']} → {status}")
        if not ic_pass:
            all_pass = False
    else:
        print("    ❌ FAIL: Insufficient data")
        all_pass = False

    # --- Test 2: Yearly Stability ---
    print("\n  [2/5] Yearly Stability...")
    yr_result = test_yearly_stability(feature_series, fwd_ret, df_index)
    if yr_result:
        yr_pass = yr_result['stability'] >= 0.7
        results['yearly'] = yr_result
        status = "✅ PASS" if yr_pass else "❌ FAIL"
        print(f"    Stability: {yr_result['stability']*100:.0f}% ({yr_result['years']} years), "
              f"Mean IC: {yr_result['mean_ic']:+.4f} → {status}")
        if not yr_pass:
            all_pass = False
    else:
        print("    ❌ FAIL: Insufficient yearly data")
        all_pass = False

    # --- Test 3: Random Baseline ---
    print("\n  [3/5] Random Baseline (permutation)...")
    rb_result = test_random_baseline(feature_series, fwd_ret)
    if rb_result:
        rb_pass = rb_result['significant']
        results['random_baseline'] = rb_result
        status = "✅ PASS" if rb_pass else "❌ FAIL"
        print(f"    Real IC: {rb_result['real_ic']:+.4f}, 95% CI: [{rb_result['ci_low']:+.4f}, {rb_result['ci_high']:+.4f}], "
              f"Perm p: {rb_result['perm_p']:.4f} → {status}")
        if not rb_pass:
            all_pass = False
    else:
        print("    ❌ FAIL: Insufficient data")
        all_pass = False

    # --- Test 4: Correlation ---
    print("\n  [4/5] Correlation with existing factors...")
    if existing_features is not None and len(existing_features.columns) > 0:
        corr_result = test_correlation(feature_series, existing_features)
        results['correlation'] = corr_result
        high_corr = {k: v for k, v in corr_result.items() if abs(v) > 0.7}
        if high_corr:
            print(f"    ⚠️ High correlation: {high_corr}")
        else:
            print(f"    ✅ Independent (max |r| < 0.7)")
    else:
        print("    Skipped (no existing factors)")

    # --- Test 5: Stable Plateau ---
    print("\n  [5/5] Stable Plateau...")
    if thresholds and holds:
        sp_result = test_stable_plateau(close, feature_series, thresholds, holds)
        results['plateau'] = sp_result
        if sp_result['stable']:
            print(f"    ✅ PASS: {len(sp_result['stable'])} stable regions found")
            for s in sp_result['stable'][:3]:
                print(f"      thresh={s['threshold']:.3f}, hold={s['hold']}: "
                      f"E={s['mean_ret']:+.3f}%, WR={s['win_rate']:.1f}%, t={s['t_stat']:.2f}")
        else:
            print("    ❌ FAIL: No stable plateau found")
            all_pass = False
    else:
        print("    Skipped (no threshold/hold specified)")

    # --- Summary ---
    print()
    print("=" * 70)
    if all_pass:
        print(f"  ✅ {feature_name} PASSED all tests → Proceed to Prototype")
    else:
        print(f"  ❌ {feature_name} FAILED → Archive and move on")
    print("=" * 70)

    return {'pass': all_pass, 'results': results}


# ============================================================
# CLI
# ============================================================

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Alpha Pipeline Runner')
    parser.add_argument('--feature', type=str, help='Built-in feature name (ret_6h, ret_96h, etc.)')
    parser.add_argument('--fwd', type=int, default=6, help='Forward period in bars (default: 6 = 24h)')
    parser.add_argument('--threshold', type=float, help='Plateau scan: entry threshold')
    parser.add_argument('--hold', type=int, help='Plateau scan: hold period in bars')
    args = parser.parse_args()

    print("Loading BTC 4H data...")
    df = load('BTC', '4H')
    df = df[df.index >= '2020-01-01'].copy()
    close = df['close']

    # 构建 feature
    if args.feature == 'ret_6h':
        feature = close.pct_change(6)
    elif args.feature == 'ret_96h':
        feature = close.pct_change(96)
    else:
        print(f"Unknown feature: {args.feature}")
        print("Built-in: ret_6h, ret_96h")
        sys.exit(1)

    # 构建已有因子 (用于相关性测试)
    existing = pd.DataFrame(index=df.index)
    existing['ret_6h'] = close.pct_change(6)
    existing['ret_96h'] = close.pct_change(96)

    # 阈值扫描参数
    thresholds = None
    holds = None
    if args.threshold and args.hold:
        t = args.threshold
        h = args.hold
        thresholds = [t - 0.004, t - 0.002, t, t + 0.002, t + 0.004]
        holds = [h - 1, h, h + 1]

    run_pipeline(
        feature_name=args.feature,
        feature_series=feature,
        close=close,
        df_index=df.index,
        fwd_period=args.fwd,
        thresholds=thresholds,
        holds=holds,
        existing_features=existing,
    )
