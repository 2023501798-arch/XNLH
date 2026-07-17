"""
Directed Alpha Search — AlphaForge 思路
========================================
不再是盲搜，而是定向搜索：

1. 从已有 validated alphas 学习什么模式有效
2. 围绕有效模式做变异生成
3. 动态选择最优因子组合

核心思想：Mine as much as you use
"""

import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import duckdb
import sqlite3
import pandas as pd
import numpy as np
from scipy import stats
from pathlib import Path
import json
import time


# ============================================================
# 配置
# ============================================================

DB_PATH = 'D:/XNLH/data/clean_data.db'
REPORT_DIR = Path('D:/XNLH/quant/reports/directed_search')
REPORT_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# 1. 学习有效模式
# ============================================================

def load_validated_alphas():
    """从 Registry 加载已验证的 alpha。"""
    conn = sqlite3.connect('D:/XNLH/data/alpha_registry.db')
    df = pd.read_sql(
        "SELECT name, ic, pf, sharpe, mdd, win_rate, trades, type "
        "FROM alphas WHERE status='validated' AND ABS(ic) > 0.01 "
        "ORDER BY ABS(ic) DESC",
        conn,
    )
    conn.close()
    return df


def analyze_patterns(alphas):
    """分析有效 alpha 的模式特征。"""
    patterns = {
        'operators': {},
        'lookback_windows': {},
        'feature_types': {},
    }

    for _, row in alphas.iterrows():
        name = row['name'].lower()

        # 统计算子使用
        for op in ['rmean', 'rstd', 'rmax', 'rmin', 'rsum', 'rank', 'zscore',
                    'delta', 'delay', 'decay', 'log', 'abs', 'sqrt', 'square',
                    'ema', 'corr', 'cov', 'green', 'dd', 'gain', 'vol', 'vratio']:
            if op in name:
                patterns['operators'][op] = patterns['operators'].get(op, 0) + 1

        # 统计回溯窗口
        for w in ['3', '6', '12', '24', '48']:
            if w in name:
                patterns['lookback_windows'][w] = patterns['lookback_windows'].get(w, 0) + 1

        # 统计特征类型
        for feat in ['ret', 'vol', 'vratio', 'green', 'dd', 'gain', 'ema', 'rsi',
                     'body', 'wick', 'range', 'funding', 'fng']:
            if feat in name:
                patterns['feature_types'][feat] = patterns['feature_types'].get(feat, 0) + 1

    return patterns


# ============================================================
# 2. 定向生成
# ============================================================

# 有效模板（从 validated alphas 学到的）
EFFECTIVE_TEMPLATES = [
    # 波动率类 (validated: vol_48, vratio_48)
    ('rstd', 'ret_{w}', [24, 48]),
    ('rmax', 'vol_{w}', [6, 12, 24]),
    ('rmin', 'vratio_{w}', [12, 24]),

    # 回撤类 (validated: dd_24, dd_48)
    ('sub', 'close', 'rmax_close_{w}'),  # dd
    ('div', 'close', 'rmax_close_{w}'),  # dd as ratio

    # 动量类 (validated: ret_24, ema20_dist)
    ('ema_dist', 'close', [10, 20, 50]),
    ('delta', 'close', [6, 12, 24]),

    # 阳线比类 (validated: green_24)
    ('green_ratio', 'ret', [12, 24, 48]),

    # 组合类 (validated: rstd(body_ratio, 48))
    ('rstd', 'body_ratio', [24, 48]),
    ('rmax', 'body_ratio', [24, 48]),

    # 资金费率类 (validated: funding_z_48h)
    ('funding_z', 'funding', [24, 48, 168]),
    ('funding_mr', 'funding', [24, 48, 168]),
]


def generate_directed_expressions(n=100):
    """基于有效模板生成定向表达式。"""
    expressions = []

    for template in EFFECTIVE_TEMPLATES:
        op = template[0]

        if op in ['rstd', 'rmax', 'rmin', 'rsum', 'rmean']:
            feat_template = template[1]
            windows = template[2]
            for w in windows:
                feat = feat_template.format(w=w)
                expr = f'{op}({feat}, {w})'
                expressions.append(expr)

        elif op == 'ema_dist':
            windows = template[2]
            for w in windows:
                expr = f'ema{w}_dist'
                expressions.append(expr)

        elif op == 'delta':
            windows = template[2]
            for w in windows:
                expr = f'delta(close, {w})'
                expressions.append(expr)

        elif op == 'green_ratio':
            windows = template[2]
            for w in windows:
                expr = f'green_{w}'
                expressions.append(expr)

        elif op == 'funding_z':
            windows = template[2]
            for w in windows:
                expr = f'funding_z_{w}'
                expressions.append(expr)

        elif op == 'funding_mr':
            windows = template[2]
            for w in windows:
                expr = f'funding_mr_{w}'
                expressions.append(expr)

    # 交叉组合
    base_feats = ['ret_24', 'vol_48', 'vratio_24', 'green_24', 'ema20_dist',
                  'dd_24', 'body_ratio', 'rsi']
    ops = ['rstd', 'rmax', 'rmin']
    windows = [12, 24, 48]

    for feat in base_feats:
        for op in ops:
            for w in windows:
                expr = f'{op}({feat}, {w})'
                if expr not in expressions:
                    expressions.append(expr)

    # 去重
    expressions = list(dict.fromkeys(expressions))
    return expressions[:n]


# ============================================================
# 3. 批量验证
# ============================================================

def compute_factor_values(df, expr):
    """计算因子值。"""
    close = df['close'].values.astype(np.float64)
    vol = df['volume'].values.astype(np.float64)
    ret = np.zeros(len(close))
    ret[1:] = close[1:] / close[:-1] - 1

    # 解析表达式
    expr = expr.strip()

    # 直接特征
    if expr in ['ret_24', 'ret_48', 'ret_6', 'ret_12']:
        w = int(expr.split('_')[1])
        vals = np.zeros(len(close))
        vals[w:] = close[w:] / close[:-w] - 1
        return vals

    if expr in ['vol_24', 'vol_48', 'vol_6', 'vol_12']:
        w = int(expr.split('_')[1])
        return pd.Series(ret).rolling(w).std().values

    if expr in ['vratio_24', 'vratio_48', 'vratio_6', 'vratio_12']:
        w = int(expr.split('_')[1])
        return vol / (pd.Series(vol).rolling(w).mean().values + 1e-10)

    if expr in ['green_24', 'green_48', 'green_12', 'green_6']:
        w = int(expr.split('_')[1])
        return pd.Series((ret > 0).astype(float)).rolling(w).mean().values

    if expr in ['dd_24', 'dd_48', 'dd_6', 'dd_12']:
        w = int(expr.split('_')[1])
        return close / pd.Series(close).rolling(w).max().values - 1

    if expr in ['gain_24', 'gain_48']:
        w = int(expr.split('_')[1])
        return close / pd.Series(close).rolling(w).min().values - 1

    if expr in ['ema10_dist', 'ema20_dist', 'ema50_dist']:
        span = int(expr.replace('ema', '').replace('_dist', ''))
        ema = pd.Series(close).ewm(span=span).mean().values
        return close / ema - 1

    if expr == 'rsi':
        gain = np.maximum(ret, 0)
        loss = np.maximum(-ret, 0)
        return 100 - 100 / (1 + pd.Series(gain).rolling(14).mean().values /
                            (pd.Series(loss).rolling(14).mean().values + 1e-10))

    if expr == 'body_ratio':
        # Need open/high/low - simplified
        return np.abs(ret) / (pd.Series(ret).rolling(24).std().values + 1e-10)

    # 滚动算子
    for op in ['rstd', 'rmax', 'rmin', 'rsum', 'rmean']:
        if expr.startswith(f'{op}('):
            inner = expr[len(op)+1:-1]
            parts = inner.split(',')
            if len(parts) == 2:
                feat_name = parts[0].strip()
                w = int(parts[1].strip())
                base = compute_factor_values(df, feat_name)
                if base is not None:
                    if op == 'rstd':
                        return pd.Series(base).rolling(w).std().values
                    elif op == 'rmax':
                        return pd.Series(base).rolling(w).max().values
                    elif op == 'rmin':
                        return pd.Series(base).rolling(w).min().values
                    elif op == 'rsum':
                        return pd.Series(base).rolling(w).sum().values
                    elif op == 'rmean':
                        return pd.Series(base).rolling(w).mean().values

    # delta
    if expr.startswith('delta('):
        inner = expr[6:-1]
        parts = inner.split(',')
        if len(parts) == 2:
            feat_name = parts[0].strip()
            w = int(parts[1].strip())
            base = compute_factor_values(df, feat_name)
            if base is not None:
                return base - np.roll(base, w)

    return None


def cross_sectional_ic(df, expr, min_syms=3):
    """计算截面 IC。"""
    symbols = df['symbol'].unique()
    ts_counts = df.groupby('ts')['symbol'].nunique()
    valid_ts = ts_counts[ts_counts >= min_syms].index

    cs_ics = []
    for ts in valid_ts[48::24]:
        feat_vals = {}
        fwd_vals = {}

        for sym in symbols:
            sym_data = df[df['symbol'] == sym].set_index('ts').sort_index()
            if ts not in sym_data.index:
                continue
            idx = sym_data.index.get_loc(ts)
            if idx < 48 or idx + 24 >= len(sym_data):
                continue

            vals = compute_factor_values(sym_data, expr)
            if vals is None:
                continue

            val = vals[idx]
            fwd = sym_data['close'].values[idx+24] / sym_data['close'].values[idx] - 1

            if np.isfinite(val) and np.isfinite(fwd):
                feat_vals[sym] = val
                fwd_vals[sym] = fwd

        if len(feat_vals) >= min_syms:
            syms = list(feat_vals.keys())
            ic, _ = stats.spearmanr([feat_vals[s] for s in syms], [fwd_vals[s] for s in syms])
            if np.isfinite(ic):
                cs_ics.append(ic)

    return cs_ics


# ============================================================
# 4. 动态选择
# ============================================================

def dynamic_selection(results, top_n=5):
    """动态选择最优因子。"""
    # 按 ICIR 排序
    for r in results:
        ics = r['cs_ics']
        if len(ics) > 10:
            r['mean_ic'] = np.mean(ics)
            r['std_ic'] = np.std(ics)
            r['icir'] = r['mean_ic'] / (r['std_ic'] + 1e-10)
            r['t_stat'] = r['mean_ic'] / (r['std_ic'] / np.sqrt(len(ics)) + 1e-10)
            r['p_val'] = 2 * (1 - stats.t.cdf(abs(r['t_stat']), len(ics)-1))
        else:
            r['mean_ic'] = 0
            r['icir'] = 0
            r['t_stat'] = 0
            r['p_val'] = 1

    # 按 |ICIR| 排序
    results.sort(key=lambda x: abs(x['icir']), reverse=True)
    return results[:top_n]


# ============================================================
# 主流程
# ============================================================

def run_directed_search():
    """运行定向搜索。"""
    print("=" * 80)
    print("DIRECTED ALPHA SEARCH — AlphaForge Style")
    print("=" * 80)

    # 1. 学习有效模式
    print("\n[1] Learning from validated alphas...")
    alphas = load_validated_alphas()
    patterns = analyze_patterns(alphas)
    print(f"    Validated alphas: {len(alphas)}")
    print(f"    Top operators: {sorted(patterns['operators'].items(), key=lambda x: -x[1])[:5]}")
    print(f"    Top windows: {sorted(patterns['lookback_windows'].items(), key=lambda x: -x[1])[:5]}")
    print(f"    Top features: {sorted(patterns['feature_types'].items(), key=lambda x: -x[1])[:5]}")

    # 2. 定向生成
    print("\n[2] Generating directed expressions...")
    expressions = generate_directed_expressions(n=50)
    print(f"    Generated: {len(expressions)} expressions")

    # 3. 加载数据
    print("\n[3] Loading data...")
    conn = sqlite3.connect(DB_PATH)

    # Crypto universe
    crypto_syms = ['BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'SOL-USDT-SWAP',
                   'HYPE-USDT-SWAP', 'ZEC-USDT-SWAP']
    placeholders = ','.join(['?' for _ in crypto_syms])
    df = pd.read_sql(
        f'SELECT * FROM ohlc_1h WHERE symbol IN ({placeholders}) ORDER BY ts',
        conn, params=crypto_syms,
    )
    conn.close()

    # Filter symbols with enough data
    counts = df.groupby('symbol').size()
    valid_syms = counts[counts >= 500].index.tolist()
    df = df[df['symbol'].isin(valid_syms)]
    print(f"    Crypto universe: {len(valid_syms)} symbols, {len(df)} rows")

    # 4. 批量验证
    print("\n[4] Running cross-sectional IC tests...")
    results = []

    for i, expr in enumerate(expressions):
        cs_ics = cross_sectional_ic(df, expr)
        if len(cs_ics) > 10:
            results.append({
                'expression': expr,
                'cs_ics': cs_ics,
            })
        if (i + 1) % 10 == 0:
            print(f"    Tested {i+1}/{len(expressions)}")

    # 5. 动态选择
    print("\n[5] Dynamic selection...")
    top = dynamic_selection(results, top_n=10)

    print(f"\n{'Expression':<40} {'IC':>8} {'ICIR':>8} {'t':>8} {'p':>8} {'N':>6}")
    print("-" * 80)
    for r in top:
        sig = '***' if r['p_val'] < 0.001 else '**' if r['p_val'] < 0.01 else '*' if r['p_val'] < 0.05 else ''
        print(f"{r['expression']:<40} {r['mean_ic']:>+8.4f} {r['icir']:>+8.3f} {r['t_stat']:>+8.2f} {r['p_val']:>8.4f} {len(r['cs_ics']):>6} {sig}")

    # 6. 保存
    ts_str = datetime.now().strftime('%Y%m%d_%H%M')
    report = {
        'timestamp': datetime.now().isoformat(),
        'patterns': patterns,
        'expressions_tested': len(expressions),
        'top': [{
            'expression': r['expression'],
            'mean_ic': r['mean_ic'],
            'icir': r['icir'],
            't_stat': r['t_stat'],
            'p_val': r['p_val'],
            'n': len(r['cs_ics']),
        } for r in top],
    }
    report_path = REPORT_DIR / f'directed_{ts_str}.json'
    with open(report_path, 'w') as f:
        json.dump(report, f, indent=2)
    print(f"\nReport: {report_path}")

    return top


if __name__ == '__main__':
    from datetime import datetime
    run_directed_search()
