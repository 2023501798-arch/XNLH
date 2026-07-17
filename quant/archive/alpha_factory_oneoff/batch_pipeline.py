"""
Batch Pipeline — 批量因子验证
================================
自动生成 → 批量求值 → IC 检验 → 筛选 → 注册

用法:
    python research/alpha_factory/batch_pipeline.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import duckdb
import pandas as pd
import numpy as np
from scipy import stats
from datetime import datetime
from pathlib import Path
import time
import json

sys.path.insert(0, 'D:/XNLH/quant')
from research.alpha_factory.operator_library import OPERATORS, WINDOWS
from research.alpha_factory.expression_generator import (
    ExpressionGenerator, ExpressionEvaluator,
    expr_to_str, expr_complexity, ALL_FEATURES
)


DB_PATH = 'D:/XNLH/data/market_data_server.duckdb'
REPORT_DIR = Path('D:/XNLH/quant/reports/alpha_factory')
REPORT_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# 数据加载
# ============================================================

def load_data(max_symbols=10, bar='1H'):
    """加载数据并计算基础特征。"""
    con = duckdb.connect(DB_PATH, read_only=True)

    counts = con.execute(f"""
        SELECT inst_id, COUNT(*) as cnt
        FROM klines WHERE bar='{bar}'
        GROUP BY inst_id
        HAVING cnt >= 1000
        ORDER BY cnt DESC
        LIMIT {max_symbols}
    """).fetchdf()

    symbols = counts['inst_id'].tolist()
    placeholders = ','.join([f"'{s}'" for s in symbols])

    df = con.execute(f"""
        SELECT inst_id, ts, open, high, low, close, vol
        FROM klines WHERE bar='{bar}' AND inst_id IN ({placeholders})
        ORDER BY inst_id, ts
    """).fetchdf()
    con.close()

    df['ts'] = pd.to_datetime(df['ts'])

    # 计算基础特征
    parts = []
    for inst, g in df.groupby('inst_id'):
        g = g.sort_values('ts').reset_index(drop=True)
        c = g['close']; h = g['high']; lo = g['low']; v = g['vol']; o = g['open']
        ret = c.pct_change(fill_method=None)
        tr = pd.concat([h-lo, (h-c.shift(1)).abs(), (lo-c.shift(1)).abs()], axis=1).max(axis=1)

        g['ret'] = ret
        g['vwap'] = (h + lo + c) / 3
        g['range'] = h - lo
        g['body'] = c - o
        g['log_ret'] = np.log(c / c.shift(1))
        g['upper_wick'] = (h - c.clip(lower=o)) / (h - lo + 1e-10)
        g['lower_wick'] = (c.clip(upper=o) - lo) / (h - lo + 1e-10)

        for w in [3, 6, 12, 24, 48]:
            g[f'ret_{w}'] = c.pct_change(w, fill_method=None)
            g[f'vol_{w}'] = ret.rolling(w).std()
            g[f'vratio_{w}'] = v / v.rolling(w).mean()
            g[f'dd_{w}'] = c / c.rolling(w).max() - 1
            g[f'gain_{w}'] = c / c.rolling(w).min() - 1
            g[f'green_{w}'] = (ret > 0).rolling(w).mean()
            g[f'range_ratio_{w}'] = tr / tr.rolling(w).mean()

        d = c.diff()
        gain_r = d.where(d>0,0).rolling(14).mean()
        loss_r = (-d.where(d<0,0)).rolling(14).mean()
        g['rsi'] = 100 - 100/(1+gain_r/(loss_r+1e-10))
        g['ema10_dist'] = c / c.ewm(span=10).mean() - 1
        g['ema20_dist'] = c / c.ewm(span=20).mean() - 1
        g['ema50_dist'] = c / c.ewm(span=50).mean() - 1
        g['vol_z'] = (v - v.rolling(48).mean()) / (v.rolling(48).std() + 1e-10)
        g['body_ratio'] = g['body'].abs() / (g['range'] + 1e-10)
        g['streak'] = np.sign(ret).rolling(10).sum()
        g['mom_3_12'] = c.pct_change(3, fill_method=None) - c.pct_change(12, fill_method=None)
        g['mom_6_24'] = c.pct_change(6, fill_method=None) - c.pct_change(24, fill_method=None)
        g['range_pos_20'] = (c - lo.rolling(20).min()) / (h.rolling(20).max() - lo.rolling(20).min() + 1e-10)
        g['range_pos_50'] = (c - lo.rolling(50).min()) / (h.rolling(50).max() - lo.rolling(50).min() + 1e-10)

        # Forward returns
        for fw in [6, 12, 24]:
            g[f'fwd_{fw}'] = c.shift(-fw) / c - 1

        parts.append(g)

    data = pd.concat(parts, ignore_index=True)
    return data, symbols


# ============================================================
# 批量验证
# ============================================================

def batch_scan(data, symbols, n_expressions=1000, max_depth=3, forward_periods=[6, 12, 24]):
    """批量生成并验证表达式。"""
    gen = ExpressionGenerator(max_depth=max_depth)

    all_results = []
    errors = 0

    for symbol in symbols:
        sym_data = data[data['inst_id'] == symbol].copy()
        sym_data = sym_data.sort_values('ts').reset_index(drop=True)

        evaluator = ExpressionEvaluator(sym_data)

        for i in range(n_expressions):
            expr = gen.generate()
            expr_str = expr_to_str(expr)
            complexity = expr_complexity(expr)

            try:
                values = evaluator.evaluate(expr)

                if values.isna().sum() > len(values) * 0.5:
                    continue

                for fw in forward_periods:
                    fw_col = f'fwd_{fw}'
                    valid = pd.DataFrame({'x': values, 'y': sym_data[fw_col]}).dropna()
                    if len(valid) < 200:
                        continue

                    ic, p = stats.spearmanr(valid['x'], valid['y'])
                    if abs(ic) > 0.02:  # 只记录有意义的
                        all_results.append({
                            'expression': expr_str,
                            'symbol': symbol,
                            'forward': fw,
                            'ic': ic,
                            'p': p,
                            'n': len(valid),
                            'complexity': complexity,
                        })
            except Exception:
                errors += 1

    return pd.DataFrame(all_results), errors


def aggregate_results(results):
    """聚合跨币种结果。"""
    if len(results) == 0:
        return pd.DataFrame()

    agg = results.groupby(['expression', 'forward', 'complexity']).agg(
        mean_ic=('ic', 'mean'),
        std_ic=('ic', 'std'),
        mean_p=('p', 'mean'),
        n_symbols=('symbol', 'nunique'),
        n_total=('n', 'sum'),
    ).reset_index()

    agg['ir'] = agg['mean_ic'] / (agg['std_ic'] + 1e-10)
    agg = agg.sort_values('mean_ic', key=abs, ascending=False)

    return agg


# ============================================================
# 主函数
# ============================================================

def main():
    print("=" * 80)
    print("ALPHA FACTORY v1 — Batch Pipeline")
    print("=" * 80)

    N_EXPR = 5000
    MAX_DEPTH = 3
    MAX_SYMBOLS = 10

    print(f"\nConfig: {N_EXPR} expressions × {MAX_SYMBOLS} symbols, max_depth={MAX_DEPTH}")

    print("\n1. Loading data...")
    data, symbols = load_data(max_symbols=MAX_SYMBOLS)
    print(f"   {len(data)} rows, {len(symbols)} symbols")

    print(f"\n2. Generating and scanning {N_EXPR} expressions...")
    t0 = time.time()
    results, errors = batch_scan(data, symbols, n_expressions=N_EXPR, max_depth=MAX_DEPTH)
    elapsed = time.time() - t0
    print(f"   Done in {elapsed:.0f}s, {len(results)} valid results, {errors} errors")

    print("\n3. Aggregating results...")
    agg = aggregate_results(results)
    print(f"   {len(agg)} unique expressions")

    # 打印 top 30
    print("\n" + "=" * 100)
    print("TOP 30 EXPRESSIONS BY |IC|")
    print("=" * 100)
    header = f"{'Expression':<55} {'Fwd':>4} {'IC':>8} {'IR':>6} {'p':>7} {'N':>4} {'Cmplx':>5}"
    print(header)
    print("-" * 100)

    for _, row in agg.head(30).iterrows():
        sig = '***' if row['mean_p'] < 0.001 else '**' if row['mean_p'] < 0.01 else '*' if row['mean_p'] < 0.05 else ''
        line = f"{row['expression'][:55]:<55} {row['forward']:>4} {row['mean_ic']:>8.4f} {row['ir']:>6.2f} {row['mean_p']:>7.4f} {row['n_symbols']:>4} {row['complexity']:>5} {sig}"
        print(line)

    # 保存
    ts = datetime.now().strftime('%Y%m%d_%H%M')
    report_path = REPORT_DIR / f'batch_{ts}.json'
    agg.head(100).to_json(report_path, orient='records', indent=2)
    print(f"\nReport saved to: {report_path}")

    # 统计
    sig_results = agg[agg['mean_p'] < 0.05]
    print(f"\n=== SUMMARY ===")
    print(f"Total expressions tested: {N_EXPR * len(symbols)}")
    print(f"Unique expressions: {len(agg)}")
    print(f"Significant (p<0.05): {len(sig_results)}")
    print(f"IC > 0.05: {len(agg[agg['mean_ic'].abs() > 0.05])}")
    print(f"IC > 0.10: {len(agg[agg['mean_ic'].abs() > 0.10])}")

    return agg


if __name__ == '__main__':
    main()
