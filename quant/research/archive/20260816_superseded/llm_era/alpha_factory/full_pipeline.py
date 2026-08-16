"""
Full Alpha Pipeline — Factory → Validation → Registry
=======================================================
闭环：生成表达式 → 求值 → 7项验证 → 自动注册

用法:
    python research/alpha_factory/full_pipeline.py
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import duckdb
import pandas as pd
import numpy as np
from scipy import stats
from datetime import datetime
from pathlib import Path
import json
import time

from research.alpha_factory.expression_generator import (
    ExpressionGenerator, ExpressionEvaluator,
    expr_to_str, expr_complexity
)
from alpha.registry import AlphaRegistry


DB_PATH = 'D:/XNLH/data/market_data_server.duckdb'
REPORT_DIR = Path('D:/XNLH/quant/reports/alpha_factory')
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# 固定 Universe
UNIVERSE = [
    'BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'SOL-USDT-SWAP',
    'HYPE-USDT-SWAP', 'ZEC-USDT-SWAP',
    'MU-USDT-SWAP', 'SKHYNIX-USDT-SWAP', 'SNDK-USDT-SWAP',
    'SOXL-USDT-SWAP', 'SPCX-USDT-SWAP', 'XAU-USDT-SWAP',
]


# ============================================================
# 数据加载
# ============================================================

def load_data(symbols=None, bar='1H'):
    """加载数据并计算基础特征。"""
    if symbols is None:
        symbols = UNIVERSE

    con = duckdb.connect(DB_PATH, read_only=True)
    placeholders = ','.join([f"'{s}'" for s in symbols])
    df = con.execute(f"""
        SELECT inst_id, ts, open, high, low, close, vol FROM klines
        WHERE bar='{bar}' AND inst_id IN ({placeholders}) ORDER BY inst_id, ts
    """).fetchdf()
    con.close()
    df['ts'] = pd.to_datetime(df['ts'])

    # 过滤数据不足的币
    counts = df.groupby('inst_id').size()
    valid = counts[counts >= 1000].index
    df = df[df['inst_id'].isin(valid)].copy()
    symbols = [s for s in symbols if s in valid]

    parts = []
    for inst, g in df.groupby('inst_id'):
        g = g.sort_values('ts').reset_index(drop=True)
        c = g['close']; h = g['high']; lo = g['low']; v = g['vol']; o = g['open']
        ret = c.pct_change(fill_method=None)
        tr = pd.concat([h-lo, (h-c.shift(1)).abs(), (lo-c.shift(1)).abs()], axis=1).max(axis=1)
        g['ret'] = ret; g['vwap'] = (h+lo+c)/3; g['range'] = h-lo; g['body'] = c-o
        g['log_ret'] = np.log(c/c.shift(1))
        g['upper_wick'] = (h-c.clip(lower=o))/(h-lo+1e-10)
        g['lower_wick'] = (c.clip(upper=o)-lo)/(h-lo+1e-10)
        for w in [3,6,12,24,48]:
            g[f'ret_{w}'] = c.pct_change(w, fill_method=None)
            g[f'vol_{w}'] = ret.rolling(w).std()
            g[f'vratio_{w}'] = v/(v.rolling(w).mean()+1e-10)
            g[f'dd_{w}'] = c/c.rolling(w).max()-1
            g[f'gain_{w}'] = c/c.rolling(w).min()-1
            g[f'green_{w}'] = (ret>0).rolling(w).mean()
            g[f'range_ratio_{w}'] = tr/(tr.rolling(w).mean()+1e-10)
        d = c.diff(); gain_r = d.where(d>0,0).rolling(14).mean()
        loss_r = (-d.where(d<0,0)).rolling(14).mean()
        g['rsi'] = 100-100/(1+gain_r/(loss_r+1e-10))
        g['ema10_dist'] = c/c.ewm(span=10).mean()-1
        g['ema20_dist'] = c/c.ewm(span=20).mean()-1
        g['ema50_dist'] = c/c.ewm(span=50).mean()-1
        g['vol_z'] = (v-v.rolling(48).mean())/(v.rolling(48).std()+1e-10)
        g['body_ratio'] = g['body'].abs()/(g['range']+1e-10)
        g['streak'] = np.sign(ret).rolling(10).sum()
        g['mom_3_12'] = c.pct_change(3, fill_method=None)-c.pct_change(12, fill_method=None)
        g['mom_6_24'] = c.pct_change(6, fill_method=None)-c.pct_change(24, fill_method=None)
        g['range_pos_20'] = (c-lo.rolling(20).min())/(h.rolling(20).max()-lo.rolling(20).min()+1e-10)
        g['range_pos_50'] = (c-lo.rolling(50).min())/(h.rolling(50).max()-lo.rolling(50).min()+1e-10)
        # Forward returns
        for fw in [6, 12, 24]:
            g[f'fwd_{fw}'] = c.shift(-fw)/c-1
        parts.append(g)
    data = pd.concat(parts, ignore_index=True)
    return data, symbols


# ============================================================
# 验证函数
# ============================================================

def test_ic(feature, fwd_ret):
    """Test 1: IC 检验"""
    valid = pd.DataFrame({'x': feature, 'y': fwd_ret}).dropna()
    if len(valid) < 200:
        return None
    ic, p = stats.spearmanr(valid['x'], valid['y'])
    return {'ic': ic, 'p': p, 'n': len(valid), 'pass': p < 0.05 and abs(ic) > 0.01}


def test_yearly_stability(feature, fwd_ret, timestamps):
    """Test 2: 年度稳定性"""
    valid = pd.DataFrame({'x': feature, 'y': fwd_ret, 'ts': timestamps}).dropna()
    if len(valid) < 500:
        return None
    valid['year'] = valid['ts'].dt.year
    years = valid['year'].unique()
    if len(years) < 2:
        return None

    sig_count = 0
    total = 0
    yearly_ics = {}
    for yr in sorted(years):
        yr_data = valid[valid['year'] == yr]
        if len(yr_data) < 50:
            continue
        ic, p = stats.spearmanr(yr_data['x'], yr_data['y'])
        yearly_ics[int(yr)] = {'ic': ic, 'p': p}
        total += 1
        if p < 0.05 and abs(ic) > 0.01:
            sig_count += 1

    stability = sig_count / total if total > 0 else 0
    return {'stability': stability, 'sig': sig_count, 'total': total, 'yearly': yearly_ics, 'pass': stability >= 0.5}


def test_permutation(feature, fwd_ret, n_perm=500):
    """Test 3: 置换检验"""
    valid = pd.DataFrame({'x': feature, 'y': fwd_ret}).dropna()
    if len(valid) < 200:
        return None
    real_ic, _ = stats.spearmanr(valid['x'], valid['y'])
    np.random.seed(42)
    perm_ics = []
    for _ in range(n_perm):
        shuffled = valid['y'].sample(frac=1).values
        ic_perm, _ = stats.spearmanr(valid['x'], shuffled)
        perm_ics.append(ic_perm)
    p_perm = (np.abs(np.array(perm_ics)) >= np.abs(real_ic)).mean()
    return {'real_ic': real_ic, 'p_perm': p_perm, 'pass': p_perm < 0.05}


def test_decay(feature, close):
    """Test 4: 衰减检验"""
    decays = {}
    for h in [3, 6, 12, 24, 48]:
        fwd = close.shift(-h)/close - 1
        valid = pd.DataFrame({'x': feature, 'y': fwd}).dropna()
        if len(valid) < 200:
            continue
        ic, p = stats.spearmanr(valid['x'], valid['y'])
        decays[h] = {'ic': ic, 'p': p}
    ics = [d['ic'] for d in decays.values()]
    if len(ics) < 3:
        return {'decays': decays, 'pass': False}
    signs = [np.sign(ic) for ic in ics if abs(ic) > 0.01]
    consistent = len(set(signs)) == 1 if len(signs) >= 3 else False
    return {'decays': decays, 'consistent': consistent, 'pass': consistent}


def test_cost(feature, fwd_ret, cost_bps=10):
    """Test 5: 成本检验"""
    valid = pd.DataFrame({'x': feature, 'y': fwd_ret}).dropna()
    valid = valid[np.isfinite(valid['x']) & np.isfinite(valid['y'])]
    if len(valid) < 200:
        return None
    valid['q'] = pd.cut(valid['x'], bins=5, labels=False)
    top = valid[valid['q'] == 4]['y'].mean()
    bot = valid[valid['q'] == 0]['y'].mean()
    ls = top - bot
    cost = cost_bps / 10000 * 2
    net = ls - cost
    return {'ls': ls, 'cost': cost, 'net': net, 'pass': net > 0}


def test_cross_sectional(feature, fwd_ret, symbols, timestamps):
    """Test 6: 截面排名检验"""
    valid = pd.DataFrame({'x': feature, 'y': fwd_ret, 'sym': symbols, 'ts': timestamps}).dropna()
    if len(valid) < 500:
        return None
    rank_ics = []
    for ts, grp in valid.groupby('ts'):
        if len(grp) < 3:
            continue
        grp = grp.copy()
        grp['rank_x'] = grp['x'].rank(pct=True)
        ic, p = stats.spearmanr(grp['rank_x'], grp['y'])
        if not np.isnan(ic):
            rank_ics.append(ic)
    if len(rank_ics) < 30:
        return None
    mean_ic = np.mean(rank_ics)
    t, p = stats.ttest_1samp(rank_ics, 0)
    return {'mean_ic': mean_ic, 't': t, 'p': p, 'n': len(rank_ics), 'pass': p < 0.05 and abs(mean_ic) > 0.005}


# ============================================================
# 主流程
# ============================================================

def run_pipeline(n_expressions=2000, max_depth=3):
    """完整闭环：生成 → 求值 → 验证 → 注册。"""
    print("=" * 80)
    print("FULL ALPHA PIPELINE — Factory → Validation → Registry")
    print("=" * 80)

    # 1. 加载数据
    print("\n[0] Loading data...")
    data, symbols = load_data()
    print(f"    {len(data)} rows, {len(symbols)} symbols: {symbols}")

    # 预计算每个 symbol 的数据
    sym_data = {}
    for sym in symbols:
        sd = data[data['inst_id'] == sym].copy().sort_values('ts').reset_index(drop=True)
        sym_data[sym] = sd

    # 2. 生成表达式（tree 和 str 一一对应）
    print(f"\n[1] Generating {n_expressions} expressions (max_depth={max_depth})...")
    gen = ExpressionGenerator(max_depth=max_depth)
    expressions = []
    seen = set()
    while len(expressions) < n_expressions:
        tree = gen.generate()
        s = expr_to_str(tree)
        if s not in seen:
            seen.add(s)
            expressions.append((tree, s))
    print(f"    {len(expressions)} unique expressions")

    # 3. 批量求值（tree → evaluator → values）
    print("\n[2] Evaluating expressions...")
    t0 = time.time()
    expr_values = {}
    errors = 0
    for tree, expr_str in expressions:
        try:
            vals = {}
            for sym in symbols:
                evaluator = ExpressionEvaluator(sym_data[sym])
                v = evaluator.evaluate(tree)
                if v.isna().sum() > len(v) * 0.5:
                    raise ValueError("too many NaN")
                vals[sym] = v
            expr_values[expr_str] = vals
        except:
            errors += 1
    elapsed = time.time() - t0
    print(f"    {len(expr_values)} evaluated, {errors} errors, {elapsed:.0f}s")

    # 4. 验证流程
    print("\n[3] Running validation pipeline...")
    passed = []
    failed_reasons = {}

    for i, (expr_str, vals) in enumerate(expr_values.items()):
        if (i + 1) % 500 == 0:
            print(f"    Progress: {i+1}/{len(expr_values)}")

        # 合并所有 symbol 的数据
        all_feat, all_fwd, all_sym, all_ts, all_close = [], [], [], [], []
        for sym in symbols:
            sd = sym_data[sym]
            v = vals[sym]
            n = min(len(v), len(sd))
            feat = v.iloc[:n].values
            fwd = sd['fwd_24'].iloc[:n].values
            ts = sd['ts'].iloc[:n].values
            close = sd['close'].iloc[:n].values
            mask = ~np.isnan(feat) & ~np.isnan(fwd)
            all_feat.extend(feat[mask])
            all_fwd.extend(fwd[mask])
            all_sym.extend([sym] * mask.sum())
            all_ts.extend(ts[mask])
            all_close.extend(close[mask])

        all_feat = pd.Series(all_feat)
        all_fwd = pd.Series(all_fwd)
        all_sym = pd.Series(all_sym)
        all_ts = pd.Series(all_ts)
        all_close = pd.Series(all_close)

        # 过滤 infinity
        mask = np.isfinite(all_feat.values) & np.isfinite(all_fwd.values)
        all_feat = all_feat[mask].reset_index(drop=True)
        all_fwd = all_fwd[mask].reset_index(drop=True)
        all_ts = pd.Series(all_ts)[mask].reset_index(drop=True)
        all_close = pd.Series(all_close)[mask].reset_index(drop=True)
        all_sym = pd.Series(all_sym)[mask].reset_index(drop=True)

        if len(all_feat) < 500:
            continue

        # Test 1: IC
        r = test_ic(all_feat, all_fwd)
        if not r or not r['pass']:
            failed_reasons['IC'] = failed_reasons.get('IC', 0) + 1
            continue

        # Test 2: Year stability
        r2 = test_yearly_stability(all_feat, all_fwd, all_ts)
        if not r2 or not r2['pass']:
            failed_reasons['YearStability'] = failed_reasons.get('YearStability', 0) + 1
            continue

        # Test 3: Permutation
        r3 = test_permutation(all_feat, all_fwd)
        if not r3 or not r3['pass']:
            failed_reasons['Permutation'] = failed_reasons.get('Permutation', 0) + 1
            continue

        # Test 4: Decay
        r4 = test_decay(all_feat, all_close)
        if not r4 or not r4['pass']:
            failed_reasons['Decay'] = failed_reasons.get('Decay', 0) + 1
            continue

        # Test 5: Cost
        r5 = test_cost(all_feat, all_fwd)
        if not r5 or not r5['pass']:
            failed_reasons['Cost'] = failed_reasons.get('Cost', 0) + 1
            continue

        # Test 6: Cross-sectional
        r6 = test_cross_sectional(all_feat, all_fwd, all_sym, all_ts)
        if not r6 or not r6['pass']:
            failed_reasons['CrossSectional'] = failed_reasons.get('CrossSectional', 0) + 1
            continue

        # 全部通过
        passed.append({
            'expression': expr_str,
            'ic': r, 'yearly': r2, 'permutation': r3,
            'decay': r4, 'cost': r5, 'cross_sectional': r6,
        })

    # 5. 输出结果
    print("\n" + "=" * 80)
    print("RESULTS")
    print("=" * 80)
    print(f"Tested: {len(expr_values)}")
    print(f"Passed ALL 6 tests: {len(passed)}")
    print(f"Failed: {sum(failed_reasons.values())}")

    if failed_reasons:
        print("\nFailure breakdown:")
        for reason, count in sorted(failed_reasons.items(), key=lambda x: -x[1]):
            print(f"  {reason}: {count}")

    if passed:
        passed.sort(key=lambda x: abs(x['ic']['ic']), reverse=True)
        print("\n" + "=" * 80)
        print("PASSED EXPRESSIONS")
        print("=" * 80)
        for p in passed[:20]:
            print(f"\n  {p['expression']}")
            print(f"    IC={p['ic']['ic']:+.4f} (p={p['ic']['p']:.4f})")
            print(f"    YearStability={p['yearly']['stability']*100:.0f}%")
            print(f"    Permutation: p={p['permutation']['p_perm']:.4f}")
            print(f"    Cost: LS={p['cost']['ls']:.4f}, net={p['cost']['net']:.4f}")
            if p['cross_sectional']:
                print(f"    CrossSection: IC={p['cross_sectional']['mean_ic']:+.4f} (p={p['cross_sectional']['p']:.4f})")

    # 6. 自动注册到 Alpha Registry
    if passed:
        print(f"\n[4] Registering {len(passed)} alphas...")
        registry = AlphaRegistry()
        for p in passed:
            alpha = registry.register(
                name=p['expression'][:50],
                type='expression',
                description=f"Auto-generated expression: {p['expression']}",
            )
            registry.record_metrics(
                alpha.id,
                ic=p['ic']['ic'],
                pf=0, sharpe=0, mdd=0, trades=0,
            )
            print(f"    Registered: {alpha.id}")

    # 7. 保存报告
    ts_str = datetime.now().strftime('%Y%m%d_%H%M')
    report = {
        'timestamp': datetime.now().isoformat(),
        'universe': symbols,
        'tested': len(expr_values),
        'passed': len(passed),
        'failed_reasons': failed_reasons,
        'passed_expressions': [
            {
                'expression': p['expression'],
                'ic': p['ic']['ic'],
                'ic_p': p['ic']['p'],
                'year_stability': p['yearly']['stability'],
                'permutation_p': p['permutation']['p_perm'],
                'cost_net': p['cost']['net'],
                'cs_ic': p['cross_sectional']['mean_ic'] if p['cross_sectional'] else None,
            }
            for p in passed
        ],
    }
    report_path = REPORT_DIR / f'full_pipeline_{ts_str}.json'
    with open(report_path, 'w') as f:
        json.dump(report, f, indent=2, default=str)
    print(f"\nReport saved to: {report_path}")

    return passed, failed_reasons


if __name__ == '__main__':
    run_pipeline(n_expressions=2000, max_depth=3)
