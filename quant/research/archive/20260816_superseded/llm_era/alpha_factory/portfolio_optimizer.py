"""
Portfolio Optimizer — 组合独立 Alpha
====================================
Sprint 3.3: 把去相关后的独立 Alpha 组合起来，跑组合回测。

方法:
    1. 等权组合 (Equal Weight)
    2. IC 加权组合 (IC Weighted)
    3. Sharpe 加权组合 (Sharpe Weighted)

用法:
    python research/alpha_factory/portfolio_optimizer.py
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

from backtest.engine import SLTPEngine
from research.alpha_factory.alpha_evaluator import (
    load_data, compute_base_features, evaluate_expression, generate_signal
)


# ============================================================
# 配置
# ============================================================

REPORT_DIR = Path('D:/XNLH/quant/reports/portfolio')
REPORT_DIR.mkdir(parents=True, exist_ok=True)

ENGINE_PARAMS = dict(
    fixed_sl=0.05,
    trailing_sl=0.03,
    take_profit=0.10,
    pos_size=0.15,      # 每个 alpha 15% 仓位
    fee=0.0002,
    slippage=0.0005,
    max_hold=48,
    bars_per_year=2190,
    leverage=1.0,
)


# ============================================================
# 组合信号生成
# ============================================================

def combine_signals(signals, weights=None, method='vote'):
    """
    组合多个信号。

    Args:
        signals: list of np.array, 每个是 -1/0/1 信号
        weights: list of float, 权重
        method: 'vote' (投票) or 'weighted' (加权平均)

    Returns:
        np.array: 组合信号 (-1/0/1)
    """
    n = len(signals[0])
    if weights is None:
        weights = [1.0 / len(signals)] * len(signals)

    if method == 'vote':
        # 投票: 加权求和，>0.5 → long, <-0.5 → short
        combined = np.zeros(n)
        for sig, w in zip(signals, weights):
            combined += sig * w
        result = np.zeros(n)
        result[combined > 0.3] = 1
        result[combined < -0.3] = -1
        return result

    elif method == 'weighted':
        # 加权平均
        combined = np.zeros(n)
        for sig, w in zip(signals, weights):
            combined += sig * w
        result = np.zeros(n)
        result[combined > 0] = 1
        result[combined < 0] = -1
        return result

    return np.zeros(n)


# ============================================================
# 主流程
# ============================================================

def optimize_portfolio(cluster_report_path=None):
    """
    组合独立 Alpha 并跑回测。

    Args:
        cluster_report_path: 聚类报告路径，None = 最新
    """
    print("=" * 80)
    print("PORTFOLIO OPTIMIZER — Sprint 3.3")
    print("=" * 80)

    # 1. 加载聚类结果
    cluster_dir = Path('D:/XNLH/quant/reports/alpha_cluster')
    if cluster_report_path is None:
        reports = sorted(cluster_dir.glob('cluster_*.json'))
        if not reports:
            print("No cluster reports found!")
            return
        cluster_report_path = reports[-1]

    print(f"\n[1] Loading cluster report: {cluster_report_path}")
    with open(cluster_report_path) as f:
        cluster_report = json.load(f)

    selected = cluster_report['selected']
    print(f"    {len(selected)} independent alphas")

    # 2. 加载数据
    print("\n[2] Loading market data...")
    df, symbols = load_data()
    print(f"    {len(df)} rows, {len(symbols)} symbols")

    # 3. 预计算特征
    print("\n[3] Pre-computing features...")
    t0 = time.time()
    sym_data = {}
    for sym in symbols:
        g = df[df['inst_id'] == sym].sort_values('ts').reset_index(drop=True)
        if len(g) < 500:
            continue
        sym_data[sym] = {
            'df': g,
            'feat': compute_base_features(g),
            'close': g['close'].values.astype(np.float64),
            'ts': g['ts'].values,
        }
    print(f"    {len(sym_data)} symbols prepared in {time.time()-t0:.1f}s")

    # 4. 逐币组合回测
    print(f"\n[4] Running portfolio backtests per symbol...")
    all_results = {}

    for sym, sd in sym_data.items():
        print(f"\n  {sym}:")
        g = sd['df']
        feat = sd['feat']
        c = sd['close']
        n = len(g)

        # 生成每个 alpha 的信号
        signals = []
        alphas_used = []
        for alpha in selected:
            expr = alpha['expression']
            vals = evaluate_expression(expr, feat)
            if vals is None:
                continue
            sig = generate_signal(vals[:n], method='quintile', threshold=0.2)
            if sig is None:
                continue
            signals.append(sig)
            alphas_used.append(alpha)

        if len(signals) < 2:
            print(f"    SKIP: only {len(signals)} valid signals")
            continue

        print(f"    {len(signals)} valid alpha signals")

        # 计算权重
        # 方法1: 等权
        equal_weights = [1.0 / len(signals)] * len(signals)

        # 方法2: IC 加权
        ic_weights = [abs(a['metrics']['ic']) for a in alphas_used]
        ic_sum = sum(ic_weights)
        ic_weights = [w / ic_sum for w in ic_weights]

        # 方法3: Sharpe 加权
        sharpe_weights = [max(0, a['metrics']['sharpe']) for a in alphas_used]
        sharpe_sum = sum(sharpe_weights)
        if sharpe_sum > 0:
            sharpe_weights = [w / sharpe_sum for w in sharpe_weights]
        else:
            sharpe_weights = equal_weights

        # 跑三种组合
        bt_df = g[['open', 'high', 'low', 'close']].iloc[:n].copy()
        bt_df.index = pd.to_datetime(g['ts'].iloc[:n])

        results = {}
        for method_name, weights in [
            ('equal_weight', equal_weights),
            ('ic_weighted', ic_weights),
            ('sharpe_weighted', sharpe_weights),
        ]:
            combined_sig = combine_signals(signals, weights, method='vote')
            sig_series = pd.Series(combined_sig, index=bt_df.index)

            engine = SLTPEngine(**ENGINE_PARAMS)
            try:
                stats_dict, trades, equity = engine.run(bt_df, sig_series)
                results[method_name] = {
                    'stats': stats_dict,
                    'trades': len(trades),
                    'equity': equity,
                }
                print(f"    {method_name}: PF={stats_dict['PF']:.2f} Sharpe={stats_dict['Sharpe']:.2f} "
                      f"MDD={stats_dict['MDD%']:.1f}% Trades={stats_dict['Trades']} "
                      f"AnnRet={stats_dict['AnnRet%']:.1f}%")
            except Exception as e:
                print(f"    {method_name}: ERROR {e}")

        all_results[sym] = results

    # 5. 汇总
    print("\n" + "=" * 80)
    print("PORTFOLIO SUMMARY")
    print("=" * 80)

    # 按方法汇总
    for method_name in ['equal_weight', 'ic_weighted', 'sharpe_weighted']:
        print(f"\n--- {method_name.upper()} ---")
        sym_stats = []
        for sym, results in all_results.items():
            if method_name in results:
                sym_stats.append({
                    'symbol': sym,
                    'pf': results[method_name]['stats']['PF'],
                    'sharpe': results[method_name]['stats']['Sharpe'],
                    'mdd': results[method_name]['stats']['MDD%'],
                    'ann_ret': results[method_name]['stats']['AnnRet%'],
                    'trades': results[method_name]['stats']['Trades'],
                })

        if sym_stats:
            avg_pf = np.mean([s['pf'] for s in sym_stats])
            avg_sharpe = np.mean([s['sharpe'] for s in sym_stats])
            avg_mdd = np.mean([s['mdd'] for s in sym_stats])
            avg_ret = np.mean([s['ann_ret'] for s in sym_stats])
            total_trades = sum(s['trades'] for s in sym_stats)

            print(f"  Avg PF: {avg_pf:.2f}")
            print(f"  Avg Sharpe: {avg_sharpe:.2f}")
            print(f"  Avg MDD: {avg_mdd:.1f}%")
            print(f"  Avg AnnRet: {avg_ret:.1f}%")
            print(f"  Total Trades: {total_trades}")

            # 按 symbol 排序
            sym_stats.sort(key=lambda x: x['sharpe'], reverse=True)
            print(f"\n  Per Symbol:")
            for s in sym_stats:
                print(f"    {s['symbol']:<20} PF={s['pf']:.2f} Sharpe={s['sharpe']:.2f} "
                      f"MDD={s['mdd']:.1f}% AnnRet={s['ann_ret']:.1f}%")

    # 6. 保存报告
    ts_str = datetime.now().strftime('%Y%m%d_%H%M')
    report = {
        'timestamp': datetime.now().isoformat(),
        'engine_params': ENGINE_PARAMS,
        'alphas_used': len(selected),
        'symbols': list(all_results.keys()),
        'results': {
            sym: {
                method: {
                    'pf': r['stats']['PF'],
                    'sharpe': r['stats']['Sharpe'],
                    'mdd': r['stats']['MDD%'],
                    'ann_ret': r['stats']['AnnRet%'],
                    'trades': r['stats']['Trades'],
                    'wr': r['stats']['WR%'],
                }
                for method, r in methods.items()
            }
            for sym, methods in all_results.items()
        },
    }
    report_path = REPORT_DIR / f'portfolio_{ts_str}.json'
    with open(report_path, 'w') as f:
        json.dump(report, f, indent=2, default=str)
    print(f"\nReport: {report_path}")

    return all_results


if __name__ == '__main__':
    optimize_portfolio()
