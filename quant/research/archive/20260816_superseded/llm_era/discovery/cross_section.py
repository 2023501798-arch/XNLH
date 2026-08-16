"""
Cross Section Discovery
========================
发现跨标的动量/均值回归规律。

核心思路：
- 每天对所有标的按过去 N 小时收益排名
- 分成 Winner / Loser / Middle 组
- 看未来 M 小时各组收益
- 如果 Winner 继续赢 → 动量
- 如果 Loser 反弹 → 均值回归

用法:
    python research/discovery/cross_section.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
from scipy import stats
from datetime import datetime
from pathlib import Path


DB_PATH = 'D:/XNLH/data/market_data.duckdb'
REPORT_DIR = Path('D:/XNLH/quant/reports/discovery')
REPORT_DIR.mkdir(parents=True, exist_ok=True)


def load_all_symbols(bar='4H'):
    """加载所有标的的 OHLCV 数据。"""
    import duckdb
    conn = duckdb.connect(DB_PATH, read_only=True)
    df = conn.execute(f"""
        SELECT inst_id as symbol, ts as timestamp, open, high, low, close, vol
        FROM klines WHERE bar = '{bar}'
        ORDER BY inst_id, ts
    """).fetchdf()
    conn.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    return df


def cross_section_momentum(df, lookback=6, forward=6, n_groups=3):
    """
    Cross-sectional Momentum / Mean Reversion 测试。

    Args:
        df: DataFrame with symbol, timestamp, close
        lookback: 回看期（bars）
        forward: 前瞻期（bars）
        n_groups: 分组数

    Returns:
        dict with group returns and statistics
    """
    symbols = df['symbol'].unique()
    all_results = []

    # 按时间切片
    timestamps = sorted(df['timestamp'].unique())

    for i in range(lookback, len(timestamps) - forward):
        ts = timestamps[i]
        ts_fwd = timestamps[i + forward]

        # 计算每个标的的 lookback 收益
        rets = {}
        for sym in symbols:
            sym_df = df[df['symbol'] == sym].sort_values('timestamp')
            current = sym_df[sym_df['timestamp'] == ts]
            past = sym_df[sym_df['timestamp'] == timestamps[i - lookback]]

            if current.empty or past.empty:
                continue

            current_price = current['close'].values[0]
            past_price = past['close'].values[0]

            if past_price > 0:
                rets[sym] = (current_price - past_price) / past_price

        if len(rets) < n_groups:
            continue

        # 排名分组
        sorted_rets = sorted(rets.items(), key=lambda x: x[1])
        group_size = len(sorted_rets) // n_groups

        groups = {}
        for g in range(n_groups):
            start = g * group_size
            end = start + group_size if g < n_groups - 1 else len(sorted_rets)
            groups[g] = [x[0] for x in sorted_rets[start:end]]

        # 计算每组的 forward 收益
        group_returns = {}
        for g, syms in groups.items():
            fwd_rets = []
            for sym in syms:
                sym_df = df[df['symbol'] == sym].sort_values('timestamp')
                current = sym_df[sym_df['timestamp'] == ts]
                future = sym_df[sym_df['timestamp'] == ts_fwd]

                if current.empty or future.empty:
                    continue

                current_price = current['close'].values[0]
                future_price = future['close'].values[0]

                if current_price > 0:
                    fwd_rets.append((future_price - current_price) / current_price)

            if fwd_rets:
                group_returns[g] = {
                    'mean': np.mean(fwd_rets),
                    'std': np.std(fwd_rets),
                    'n': len(fwd_rets),
                }

        all_results.append({
            'timestamp': ts,
            'lookback': lookback,
            'forward': forward,
            'groups': group_returns,
            'n_symbols': len(rets),
        })

    return all_results


def analyze_results(results, group_names=None):
    """分析 Cross Section 结果。"""
    if not results:
        return None

    if group_names is None:
        n_groups = len(results[0]['groups'])
        group_names = ['Loser', 'Middle', 'Winner'] if n_groups == 3 else [f'G{i}' for i in range(n_groups)]

    # 汇总每组收益
    group_stats = {}
    for g_idx in range(len(group_names)):
        returns = [r['groups'][g_idx]['mean'] for r in results if g_idx in r['groups']]
        if returns:
            group_stats[group_names[g_idx]] = {
                'mean_return': np.mean(returns) * 100,
                'std': np.std(returns) * 100,
                'win_rate': np.mean([1 for r in returns if r > 0]) / len(returns) * 100,
                'n': len(returns),
                't_stat': np.mean(returns) / (np.std(returns) / np.sqrt(len(returns)) + 1e-10),
            }

    # Long-Short spread
    if 'Winner' in group_stats and 'Loser' in group_stats:
        ls_returns = []
        for r in results:
            if 0 in r['groups'] and len(r['groups']) - 1 in r['groups']:
                w_ret = r['groups'][len(r['groups']) - 1]['mean']
                l_ret = r['groups'][0]['mean']
                ls_returns.append(w_ret - l_ret)

        if ls_returns:
            group_stats['Long-Short'] = {
                'mean_return': np.mean(ls_returns) * 100,
                'std': np.std(ls_returns) * 100,
                'win_rate': np.mean([1 for r in ls_returns if r > 0]) / len(ls_returns) * 100,
                'n': len(ls_returns),
                't_stat': np.mean(ls_returns) / (np.std(ls_returns) / np.sqrt(len(ls_returns)) + 1e-10),
            }

    return group_stats


def run_cross_section_discovery():
    """运行 Cross Section Discovery。"""
    print("=" * 70)
    print("  Cross Section Discovery")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 70)

    print("\nLoading data...")
    df = load_all_symbols('4H')
    symbols = df['symbol'].unique()
    print(f"Loaded {len(df)} rows, {len(symbols)} symbols")

    # 测试不同 lookback/forward 组合
    configs = [
        (6, 6, '6h lookback, 6h forward'),
        (6, 24, '6h lookback, 24h forward'),
        (24, 6, '24h lookback, 6h forward'),
        (24, 24, '24h lookback, 24h forward'),
    ]

    all_findings = []

    for lookback, forward, desc in configs:
        print(f"\n{'='*70}")
        print(f"  {desc}")
        print(f"{'='*70}")

        results = cross_section_momentum(df, lookback=lookback, forward=forward, n_groups=3)
        stats = analyze_results(results)

        if stats:
            print(f"\n{'Group':<12} {'Return%':>10} {'WinRate':>10} {'t-stat':>8} {'N':>6}")
            print("-" * 50)
            for name, s in stats.items():
                sig = '*' if abs(s['t_stat']) > 2.0 else ''
                print(f"{name:<12} {s['mean_return']:>+10.3f} {s['win_rate']:>10.1f} {s['t_stat']:>8.2f} {sig} {s['n']:>6}")

            # 检查是否有显著发现
            for name, s in stats.items():
                if abs(s['t_stat']) > 2.0 and abs(s['mean_return']) > 0.1:
                    all_findings.append({
                        'type': 'cross_section',
                        'lookback': lookback,
                        'forward': forward,
                        'group': name,
                        'return': s['mean_return'],
                        't_stat': s['t_stat'],
                        'win_rate': s['win_rate'],
                        'desc': desc,
                    })

    # 总结
    print("\n" + "=" * 70)
    print("  Summary")
    print("=" * 70)

    if all_findings:
        print(f"\nFound {len(all_findings)} significant patterns:")
        for f in all_findings:
            direction = 'momentum' if f['return'] > 0 else 'mean_reversion'
            print(f"  {f['desc']}: {f['group']} → {f['return']:+.3f}% (t={f['t_stat']:.2f}, {direction})")
    else:
        print("\nNo significant cross-sectional patterns found.")

    # 保存报告
    report_path = REPORT_DIR / f"cross_section_{datetime.now().strftime('%Y%m%d_%H%M')}.md"
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(f"# Cross Section Discovery Report\n\n")
        f.write(f"**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
        f.write(f"**Symbols:** {len(symbols)}\n\n")

        for finding in all_findings:
            f.write(f"## {finding['desc']}\n\n")
            f.write(f"- Group: {finding['group']}\n")
            f.write(f"- Return: {finding['return']:+.3f}%\n")
            f.write(f"- t-stat: {finding['t_stat']:.2f}\n")
            f.write(f"- Win Rate: {finding['win_rate']:.1f}%\n\n")

    print(f"\nReport saved: {report_path}")
    return all_findings


if __name__ == '__main__':
    run_cross_section_discovery()
