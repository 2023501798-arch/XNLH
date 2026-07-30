"""
VP因子Walk-Forward验证 + 分位收益分析
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from scipy import stats
from research.features.vp import compute_all


def load_data(symbol='BTC-USDT-SWAP'):
    """加载OHLCV数据"""
    con = sqlite3.connect('D:/XNLH/data/clean_data.db')
    df = pd.read_sql(f"""
        SELECT ts, open, high, low, close, volume
        FROM ohlc_1h
        WHERE symbol='{symbol}'
        ORDER BY ts
    """, con)
    con.close()
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    return df


def walk_forward_test(df, window=48, fwd_period=6, is_months=12, oos_months=6, step_months=6):
    """
    Walk-Forward验证

    Args:
        df: OHLCV数据
        window: VP计算窗口
        fwd_period: 预测周期
        is_months: 样本内窗口（月）
        oos_months: 样本外窗口（月）
        step_months: 滑动步长（月）
    """
    # 计算VP因子
    vp = compute_all(df, window=window, n_bins=20, step=1)

    # 计算未来收益
    fwd_ret = df['close'].shift(-fwd_period) / df['close'] - 1

    # 对齐数据
    common_idx = vp.index.intersection(fwd_ret.dropna().index)
    vp = vp.loc[common_idx]
    fwd_ret = fwd_ret.loc[common_idx]

    # 获取年月
    years = sorted(vp.index.year.unique())
    months = sorted(vp.index.month.unique())

    results = []

    # 滑动窗口
    for start_year in years:
        for start_month in range(1, 13, step_months):
            # 样本内范围
            is_end_month = start_month + is_months - 1
            is_end_year = start_year + (is_end_month - 1) // 12
            is_end_month = ((is_end_month - 1) % 12) + 1

            # 样本外范围
            oos_start_month = is_end_month + 1
            oos_start_year = is_end_year + (oos_start_month - 1) // 12
            oos_start_month = ((oos_start_month - 1) % 12) + 1

            oos_end_month = oos_start_month + oos_months - 1
            oos_end_year = oos_start_year + (oos_end_month - 1) // 12
            oos_end_month = ((oos_end_month - 1) % 12) + 1

            # 筛选数据
            is_mask = (
                (vp.index.year > start_year) |
                ((vp.index.year == start_year) & (vp.index.month >= start_month))
            ) & (
                (vp.index.year < is_end_year) |
                ((vp.index.year == is_end_year) & (vp.index.month <= is_end_month))
            )

            oos_mask = (
                (vp.index.year > oos_start_year) |
                ((vp.index.year == oos_start_year) & (vp.index.month >= oos_start_month))
            ) & (
                (vp.index.year < oos_end_year) |
                ((vp.index.year == oos_end_year) & (vp.index.month <= oos_end_month))
            )

            is_data = vp[is_mask]
            oos_data = vp[oos_mask]

            if len(is_data) < 100 or len(oos_data) < 50:
                continue

            # 样本内IC
            is_ic, is_p = stats.spearmanr(is_data['va_position'], fwd_ret.loc[is_data.index])

            # 样本外IC
            oos_ic, oos_p = stats.spearmanr(oos_data['va_position'], fwd_ret.loc[oos_data.index])

            results.append({
                'is_period': f'{start_year}-{start_month:02d} to {is_end_year}-{is_end_month:02d}',
                'oos_period': f'{oos_start_year}-{oos_start_month:02d} to {oos_end_year}-{oos_end_month:02d}',
                'is_ic': is_ic,
                'is_p': is_p,
                'oos_ic': oos_ic,
                'oos_p': oos_p,
                'is_obs': len(is_data),
                'oos_obs': len(oos_data),
            })

    return pd.DataFrame(results)


def quintile_analysis(df, window=48, fwd_period=6):
    """
    分位收益分析

    将因子值分成5个分位，检查每个分位的平均收益
    """
    # 计算VP因子
    vp = compute_all(df, window=window, n_bins=20, step=6)

    # 计算未来收益
    fwd_ret = df['close'].shift(-fwd_period) / df['close'] - 1

    # 对齐数据
    common_idx = vp.index.intersection(fwd_ret.dropna().index)
    vp = vp.loc[common_idx]
    fwd_ret = fwd_ret.loc[common_idx]

    # 分位收益
    results = []
    for factor_name in ['va_position', 'poc_distance', 'vp_skew', 'vp_concentration']:
        if factor_name not in vp.columns:
            continue

        factor_vals = vp[factor_name]
        fwd_vals = fwd_ret

        # 分成5个分位
        try:
            quintiles = pd.qcut(factor_vals, 5, labels=False, duplicates='drop')
        except:
            continue

        # 每个分位的平均收益
        q_returns = []
        for q in range(5):
            mask = quintiles == q
            if mask.sum() > 50:
                avg_ret = fwd_vals[mask].mean()
                q_returns.append({
                    'quintile': q + 1,
                    'avg_return': avg_ret,
                    'count': mask.sum(),
                })

        # 单调性检验
        if len(q_returns) >= 3:
            returns = [r['avg_return'] for r in q_returns]
            monotonic = all(returns[i] <= returns[i+1] for i in range(len(returns)-1)) or \
                       all(returns[i] >= returns[i+1] for i in range(len(returns)-1))
        else:
            monotonic = False

        # 多空收益
        if len(q_returns) >= 2:
            long_short = q_returns[-1]['avg_return'] - q_returns[0]['avg_return']
        else:
            long_short = 0

        results.append({
            'factor': factor_name,
            'quintiles': q_returns,
            'monotonic': monotonic,
            'long_short': long_short,
        })

    return results


def main():
    print('='*80)
    print('VP FACTOR WALK-FORWARD + QUINTILE ANALYSIS')
    print('='*80)

    # 加载数据
    symbol = 'BTC-USDT-SWAP'
    print(f'\nLoading {symbol}...')
    df = load_data(symbol)
    print(f'Data: {len(df)} rows')

    # Walk-Forward验证
    print('\n' + '='*80)
    print('WALK-FORWARD VALIDATION')
    print('='*80)

    wf_results = walk_forward_test(df, window=48, fwd_period=6)
    if len(wf_results) > 0:
        print(f'\nWalk-Forward windows: {len(wf_results)}')
        print(f'\n{"IS Period":<30s} {"OOS Period":<30s} {"IS IC":>8s} {"OOS IC":>8s} {"OOS p":>8s}')
        print('-'*85)

        for _, row in wf_results.iterrows():
            print(f'{row["is_period"]:<30s} {row["oos_period"]:<30s} {row["is_ic"]:>+8.4f} {row["oos_ic"]:>+8.4f} {row["oos_p"]:>8.4f}')

        # 统计
        oos_positive = (wf_results['oos_ic'] > 0).sum()
        oos_significant = (wf_results['oos_p'] < 0.05).sum()
        print(f'\nOOS IC > 0: {oos_positive}/{len(wf_results)} ({oos_positive/len(wf_results)*100:.1f}%)')
        print(f'OOS significant (p<0.05): {oos_significant}/{len(wf_results)} ({oos_significant/len(wf_results)*100:.1f}%)')

        # IS和OOS IC的相关性
        is_oos_corr, _ = stats.spearmanr(wf_results['is_ic'], wf_results['oos_ic'])
        print(f'IS-OOS IC correlation: {is_oos_corr:.4f}')

    # 分位收益分析
    print('\n' + '='*80)
    print('QUINTILE ANALYSIS')
    print('='*80)

    quintile_results = quintile_analysis(df, window=48, fwd_period=6)
    for result in quintile_results:
        print(f'\n{result["factor"]}:')
        print(f'  Monotonic: {"✓" if result["monotonic"] else "✗"}')
        print(f'  Long-Short Return: {result["long_short"]:+.4f}')
        print(f'  Quintile Returns:')
        for q in result['quintiles']:
            print(f'    Q{q["quintile"]}: {q["avg_return"]:+.4f} (n={q["count"]})')


if __name__ == '__main__':
    main()
