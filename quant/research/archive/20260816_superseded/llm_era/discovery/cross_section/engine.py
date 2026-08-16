"""
Cross Section Alpha Engine
===========================
在每个时间截面上，对所有币按过去 N 小时收益率排名。
测试：买入 Loser/Winner/Quantile 后，未来 M 小时的收益。

支持：
- 多种 lookback (3h, 6h, 12h, 24h)
- 多种 forward (6h, 12h, 24h)
- 多种分组 (Loser/Winner/Quantile)
- 条件过滤 (ATR, Funding, Volume, Regime)
- 交易成本 (手续费 + 滑点)
- 年度稳定性分析
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import duckdb
import pandas as pd
import numpy as np
from scipy import stats
from datetime import datetime
from pathlib import Path


DB_PATH = 'D:/XNLH/data/market_data_server.duckdb'
REPORT_DIR = Path('D:/XNLH/quant/reports/discovery/cross_section')
REPORT_DIR.mkdir(parents=True, exist_ok=True)


def load_hourly_data(min_bars=500):
    """加载所有币的 1H 数据。"""
    con = duckdb.connect(DB_PATH, read_only=True)
    df = con.execute("""
        SELECT inst_id, ts, open, high, low, close, vol
        FROM klines
        WHERE bar='1H'
        ORDER BY inst_id, ts
    """).fetchdf()
    con.close()

    # 过滤数据不足的币
    counts = df.groupby('inst_id').size()
    valid = counts[counts >= min_bars].index
    df = df[df['inst_id'].isin(valid)].copy()
    df['ts'] = pd.to_datetime(df['ts'])
    return df


def load_funding_rate():
    """加载 funding rate 数据。"""
    con = duckdb.connect(DB_PATH, read_only=True)
    fr = con.execute("SELECT symbol, ts, funding_rate FROM fr_8h ORDER BY symbol, ts").fetchdf()
    con.close()
    fr['ts'] = pd.to_datetime(fr['ts'])
    return fr


def compute_cross_section_features(df):
    """
    计算截面特征。
    在每个时间点，对所有币计算：
    - 过去 N 小时收益率 (ret_lookback)
    - 过去 N 小时波动率 (vol_lookback)
    - 过去 N 小时 ATR (atr_lookback)
    - 未来 M 小时收益率 (ret_forward) — 作为标签
    """
    # 按币种计算
    results = []
    for inst, gdf in df.groupby('inst_id'):
        gdf = gdf.sort_values('ts').reset_index(drop=True)
        close = gdf['close']
        high = gdf['high']
        low = gdf['low']
        vol = gdf['vol']
        ret = close.pct_change()

        # Lookback 收益率
        for lb in [3, 6, 12, 24]:
            gdf[f'ret_{lb}h'] = close.pct_change(lb)

        # Lookback 波动率
        for lb in [6, 12, 24]:
            gdf[f'vol_{lb}h'] = ret.rolling(lb).std()

        # ATR
        tr = pd.concat([
            high - low,
            (high - close.shift(1)).abs(),
            (low - close.shift(1)).abs(),
        ], axis=1).max(axis=1)
        for lb in [6, 12, 24]:
            gdf[f'atr_{lb}h'] = tr.rolling(lb).mean() / close

        # Volume ratio
        for lb in [6, 12, 24]:
            gdf[f'vol_ratio_{lb}h'] = vol / vol.rolling(lb).mean()

        # Forward 收益率 (标签)
        for fw in [6, 12, 24]:
            gdf[f'ret_fwd_{fw}h'] = close.shift(-fw) / close - 1

        # 成交量 Z-score
        gdf['vol_z'] = (vol - vol.rolling(48).mean()) / (vol.rolling(48).std() + 1e-10)

        results.append(gdf)

    return pd.concat(results, ignore_index=True)


def compute_rank_cross_section(df, lookback_col, forward_col, n_groups=5):
    """
    在每个时间截面上，按 lookback_col 排名，分成 n_groups 组。
    计算每组的平均 forward 收益率。
    """
    # 只保留有完整数据的行
    subset = df.dropna(subset=[lookback_col, forward_col])

    # 按时间分组
    grouped = subset.groupby('ts')

    results = []
    for ts, group in grouped:
        if len(group) < n_groups * 2:  # 至少每组 2 个币
            continue

        # 按 lookback 排名
        group = group.copy()
        group['rank'] = group[lookback_col].rank(pct=True)

        # 分组
        group['quantile'] = pd.cut(group['rank'], bins=n_groups, labels=False)

        # 每组的平均 forward 收益
        for q in range(n_groups):
            q_data = group[group['quantile'] == q]
            if len(q_data) > 0:
                results.append({
                    'ts': ts,
                    'quantile': q,
                    'mean_fwd_return': q_data[forward_col].mean(),
                    'n_coins': len(q_data),
                    'mean_lookback': q_data[lookback_col].mean(),
                })

    return pd.DataFrame(results)


def compute_long_short_return(quantile_results, long_q=0, short_q=4):
    """
    计算 Long-Short 策略收益。
    long_q: 买入的分位数 (0=Loser, 4=Winner)
    short_q: 做空的分位数
    """
    # 按时间 pivot
    pivot = quantile_results.pivot_table(
        index='ts', columns='quantile', values='mean_fwd_return'
    )

    if long_q not in pivot.columns or short_q not in pivot.columns:
        return None

    # Long-Short
    ls = pivot[long_q] - pivot[short_q]
    return ls


def apply_transaction_cost(ls_returns, cost_bps=10):
    """
    应用交易成本。
    cost_bps: 每笔交易的成本 (basis points)
    假设：每次调仓双边各一次 = 2x cost
    """
    cost = cost_bps / 10000 * 2  # 双边
    return ls_returns - cost


def analyze_results(ls_returns, label):
    """分析 Long-Short 策略结果。"""
    ls = ls_returns.dropna()
    if len(ls) == 0:
        return None

    # 总收益
    total_return = (1 + ls).prod() - 1

    # 年化收益 (假设 1H 数据)
    n_hours = len(ls)
    n_years = n_hours / (365.25 * 24)
    annual_return = (1 + total_return) ** (1 / max(n_years, 0.01)) - 1 if n_years > 0 else 0

    # 夏普率
    sharpe = ls.mean() / (ls.std() + 1e-10) * np.sqrt(365.25 * 24)

    # 最大回撤
    cum = (1 + ls).cumprod()
    peak = cum.cummax()
    dd = (cum - peak) / peak
    mdd = dd.min()

    # 胜率
    win_rate = (ls > 0).mean()

    # t 检验
    t_stat, p_value = stats.ttest_1samp(ls, 0)

    # 年度分析
    yearly = {}
    for year in sorted(ls.index.year.unique()):
        year_ls = ls[ls.index.year == year]
        if len(year_ls) > 10:
            yearly[year] = {
                'return': (1 + year_ls).prod() - 1,
                'sharpe': year_ls.mean() / (year_ls.std() + 1e-10) * np.sqrt(365.25 * 24),
                'win_rate': (year_ls > 0).mean(),
                'n': len(year_ls),
            }

    return {
        'label': label,
        'total_return': total_return,
        'annual_return': annual_return,
        'sharpe': sharpe,
        'mdd': mdd,
        'win_rate': win_rate,
        't_stat': t_stat,
        'p_value': p_value,
        'n_observations': len(ls),
        'yearly': yearly,
    }


def run_cross_section_scan():
    """
    运行 Cross Section 全量扫描。
    测试多种 lookback × forward × 分组组合。
    """
    print("=" * 60)
    print("Cross Section Alpha Scan")
    print("=" * 60)

    # 加载数据
    print("\n1. Loading data...")
    df = load_hourly_data(min_bars=500)
    print(f"   Loaded {len(df)} rows, {df['inst_id'].nunique()} symbols")

    # 计算特征
    print("2. Computing features...")
    df = compute_cross_section_features(df)

    # 测试参数组合
    lookbacks = ['ret_3h', 'ret_6h', 'ret_12h', 'ret_24h']
    forwards = ['ret_fwd_6h', 'ret_fwd_12h', 'ret_fwd_24h']
    n_groups_list = [3, 5, 10]

    results = []

    for lb in lookbacks:
        for fw in forwards:
            for n_groups in n_groups_list:
                print(f"\n3. Testing {lb} → {fw}, {n_groups} groups...")

                # 计算分位数收益
                qr = compute_rank_cross_section(df, lb, fw, n_groups)
                if len(qr) == 0:
                    continue

                # Long Loser
                ls_loser = compute_long_short_return(qr, long_q=0, short_q=n_groups-1)
                if ls_loser is not None:
                    # 无成本
                    r = analyze_results(ls_loser, f"{lb}→{fw} Loser-Long {n_groups}G (no cost)")
                    if r:
                        r['lookback'] = lb
                        r['forward'] = fw
                        r['n_groups'] = n_groups
                        r['side'] = 'loser_long'
                        r['cost_bps'] = 0
                        results.append(r)

                    # 有成本
                    for cost in [5, 10, 20]:
                        ls_cost = apply_transaction_cost(ls_loser, cost)
                        r = analyze_results(ls_cost, f"{lb}→{fw} Loser-Long {n_groups}G ({cost}bps)")
                        if r:
                            r['lookback'] = lb
                            r['forward'] = fw
                            r['n_groups'] = n_groups
                            r['side'] = 'loser_long'
                            r['cost_bps'] = cost
                            results.append(r)

                # Long Winner
                ls_winner = compute_long_short_return(qr, long_q=n_groups-1, short_q=0)
                if ls_winner is not None:
                    r = analyze_results(ls_winner, f"{lb}→{fw} Winner-Long {n_groups}G (no cost)")
                    if r:
                        r['lookback'] = lb
                        r['forward'] = fw
                        r['n_groups'] = n_groups
                        r['side'] = 'winner_long'
                        r['cost_bps'] = 0
                        results.append(r)

                    for cost in [5, 10, 20]:
                        ls_cost = apply_transaction_cost(ls_winner, cost)
                        r = analyze_results(ls_cost, f"{lb}→{fw} Winner-Long {n_groups}G ({cost}bps)")
                        if r:
                            r['lookback'] = lb
                            r['forward'] = fw
                            r['n_groups'] = n_groups
                            r['side'] = 'winner_long'
                            r['cost_bps'] = cost
                            results.append(r)

    return results


def print_results(results):
    """打印结果。"""
    # 按 t-stat 排序
    results.sort(key=lambda x: abs(x['t_stat']), reverse=True)

    print("\n" + "=" * 100)
    print("CROSS SECTION ALPHA SCAN RESULTS")
    print("=" * 100)
    print(f"{'Label':<50} {'Return':>8} {'Sharpe':>7} {'MDD':>8} {'WR':>6} {'t-stat':>7} {'p-val':>8}")
    print("-" * 100)

    for r in results[:30]:  # Top 30
        print(f"{r['label']:<50} {r['total_return']:>7.1%} {r['sharpe']:>7.2f} {r['mdd']:>7.1%} {r['win_rate']:>5.1%} {r['t_stat']:>7.2f} {r['p_value']:>8.4f}")

    # 打印年度分析 (top 5)
    print("\n" + "=" * 100)
    print("YEARLY BREAKDOWN (Top 5)")
    print("=" * 100)

    for r in results[:5]:
        print(f"\n{r['label']}:")
        for year, yr in sorted(r['yearly'].items()):
            print(f"  {year}: Return={yr['return']:.1%} Sharpe={yr['sharpe']:.2f} WR={yr['win_rate']:.1%} N={yr['n']}")


def save_report(results):
    """保存报告。"""
    ts = datetime.now().strftime('%Y%m%d_%H%M')
    report_path = REPORT_DIR / f'scan_{ts}.md'

    results.sort(key=lambda x: abs(x['t_stat']), reverse=True)

    with open(report_path, 'w', encoding='utf-8') as f:
        f.write("# Cross Section Alpha Scan Report\n\n")
        f.write(f"**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n")

        f.write("## Top 20 by |t-stat|\n\n")
        f.write("| Label | Return | Sharpe | MDD | WR | t-stat | p-val |\n")
        f.write("|-------|--------|--------|-----|-----|--------|-------|\n")
        for r in results[:20]:
            f.write(f"| {r['label']} | {r['total_return']:.1%} | {r['sharpe']:.2f} | {r['mdd']:.1%} | {r['win_rate']:.1%} | {r['t_stat']:.2f} | {r['p_value']:.4f} |\n")

        # 年度分析 (top 5)
        f.write("\n## Yearly Breakdown (Top 5)\n\n")
        for r in results[:5]:
            f.write(f"### {r['label']}\n\n")
            f.write("| Year | Return | Sharpe | WR | N |\n")
            f.write("|------|--------|--------|-----|---|\n")
            for year, yr in sorted(r['yearly'].items()):
                f.write(f"| {year} | {yr['return']:.1%} | {yr['sharpe']:.2f} | {yr['win_rate']:.1%} | {yr['n']} |\n")
            f.write("\n")

    print(f"\nReport saved to: {report_path}")
    return report_path


if __name__ == '__main__':
    results = run_cross_section_scan()
    print_results(results)
    save_report(results)
