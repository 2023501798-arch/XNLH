"""
VP因子ETH验证
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from scipy import stats
from research.features.vp import compute_all


def load_data(symbol='ETH-USDT-SWAP'):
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


def compute_forward_returns(close, periods=[6, 12, 24]):
    """计算未来收益"""
    fwd = pd.DataFrame(index=close.index)
    for p in periods:
        fwd[f'fwd_{p}h'] = close.shift(-p) / close - 1
    return fwd


def validate_factor(factor_vals, fwd_ret, name):
    """验证单个因子"""
    df = pd.DataFrame({'factor': factor_vals, 'fwd_ret': fwd_ret}).dropna()
    if len(df) < 100:
        return None

    ic, p = stats.spearmanr(df['factor'], df['fwd_ret'])

    # IR
    rolling_ics = []
    window = 50
    for i in range(window, len(df)):
        chunk = df.iloc[i-window:i]
        if len(chunk) >= 30:
            ric, _ = stats.spearmanr(chunk['factor'], chunk['fwd_ret'])
            rolling_ics.append(ric)

    if rolling_ics:
        ic_mean = np.mean(rolling_ics)
        ic_std = np.std(rolling_ics)
        ir = ic_mean / ic_std if ic_std > 0 else 0
    else:
        ir = 0

    return {
        'name': name, 'obs': len(df), 'ic': ic, 'p': p, 'ir': ir,
    }


def walk_forward_test(df, window=48, fwd_period=6, is_months=12, oos_months=6, step_months=6):
    """Walk-Forward验证"""
    vp = compute_all(df, window=window, n_bins=20, step=1)
    fwd_ret = df['close'].shift(-fwd_period) / df['close'] - 1

    common_idx = vp.index.intersection(fwd_ret.dropna().index)
    vp = vp.loc[common_idx]
    fwd_ret = fwd_ret.loc[common_idx]

    years = sorted(vp.index.year.unique())
    results = []

    for start_year in years:
        for start_month in range(1, 13, step_months):
            is_end_month = start_month + is_months - 1
            is_end_year = start_year + (is_end_month - 1) // 12
            is_end_month = ((is_end_month - 1) % 12) + 1

            oos_start_month = is_end_month + 1
            oos_start_year = is_end_year + (oos_start_month - 1) // 12
            oos_start_month = ((oos_start_month - 1) % 12) + 1

            oos_end_month = oos_start_month + oos_months - 1
            oos_end_year = oos_start_year + (oos_end_month - 1) // 12
            oos_end_month = ((oos_end_month - 1) % 12) + 1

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

            is_ic, _ = stats.spearmanr(is_data['va_position'], fwd_ret.loc[is_data.index])
            oos_ic, oos_p = stats.spearmanr(oos_data['va_position'], fwd_ret.loc[oos_data.index])

            results.append({
                'is_period': f'{start_year}-{start_month:02d} to {is_end_year}-{is_end_month:02d}',
                'oos_period': f'{oos_start_year}-{oos_start_month:02d} to {oos_end_year}-{oos_end_month:02d}',
                'is_ic': is_ic,
                'oos_ic': oos_ic,
                'oos_p': oos_p,
            })

    return pd.DataFrame(results)


def main():
    print('='*80)
    print('VP FACTOR VALIDATION — ETH')
    print('='*80)

    # 加载ETH数据
    symbol = 'ETH-USDT-SWAP'
    print(f'\nLoading {symbol}...')
    df = load_data(symbol)
    print(f'Data: {len(df)} rows, {df.index[0]} to {df.index[-1]}')

    fwd = compute_forward_returns(df['close'], [6, 12, 24])

    # 测试不同窗口
    windows = [24, 36, 48]
    fwd_periods = [6, 12, 24]

    results = []

    print('\n' + '='*80)
    print('IC/IR TEST')
    print('='*80)

    for window in windows:
        print(f'\n--- Window: {window} bars ---')
        vp = compute_all(df, window=window, n_bins=20, step=6)

        for fwd_p in fwd_periods:
            if 'va_position' in vp.columns and f'fwd_{fwd_p}h' in fwd.columns:
                common_idx = vp.index.intersection(fwd.index)
                if len(common_idx) > 100:
                    result = validate_factor(
                        vp.loc[common_idx, 'va_position'],
                        fwd.loc[common_idx, f'fwd_{fwd_p}h'],
                        f'w{window}_f{fwd_p}'
                    )
                    if result:
                        result['window'] = window
                        result['fwd_period'] = fwd_p
                        results.append(result)

                        sig = "***" if result['p'] < 0.01 else "**" if result['p'] < 0.05 else "*" if result['p'] < 0.1 else ""
                        print(f'  f{fwd_p:2d}h: IC={result["ic"]:+.4f} IR={result["ir"]:+.4f} p={result["p"]:.4f} {sig}')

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

        oos_positive = (wf_results['oos_ic'] > 0).sum()
        oos_significant = (wf_results['oos_p'] < 0.05).sum()
        print(f'\nOOS IC > 0: {oos_positive}/{len(wf_results)} ({oos_positive/len(wf_results)*100:.1f}%)')
        print(f'OOS significant (p<0.05): {oos_significant}/{len(wf_results)} ({oos_significant/len(wf_results)*100:.1f}%)')

    # 汇总
    print('\n' + '='*80)
    print('SUMMARY: BTC vs ETH')
    print('='*80)

    df_results = pd.DataFrame(results)
    if len(df_results) > 0:
        print('\nETH va_position IC by window and forward period:')
        pivot = df_results.pivot_table(values='ic', index='window', columns='fwd_period')
        print(pivot.to_string())


if __name__ == '__main__':
    main()
