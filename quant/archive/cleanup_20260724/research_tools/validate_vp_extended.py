"""
VP因子扩展验证 — 测试不同窗口和参数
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

    # 分位收益
    try:
        df['q'] = pd.qcut(df['factor'], 5, labels=False, duplicates='drop')
        q_ret = df.groupby('q')['fwd_ret'].mean()
        spread = q_ret.iloc[-1] - q_ret.iloc[0] if len(q_ret) >= 2 else 0
        monotonic = all(q_ret.iloc[i] <= q_ret.iloc[i+1] for i in range(len(q_ret)-1))
    except:
        spread = 0
        monotonic = False

    return {
        'name': name, 'obs': len(df), 'ic': ic, 'p': p,
        'ir': ir, 'spread': spread, 'monotonic': monotonic,
    }


def main():
    print('='*80)
    print('VP FACTOR EXTENDED VALIDATION — va_position')
    print('='*80)

    # 加载数据
    symbol = 'BTC-USDT-SWAP'
    print(f'\nLoading {symbol}...')
    df = load_data(symbol)
    print(f'Data: {len(df)} rows, {df.index[0]} to {df.index[-1]}')

    fwd = compute_forward_returns(df['close'], [6, 12, 24])

    # 测试不同窗口
    windows = [24, 36, 48, 72, 96]
    fwd_periods = [6, 12, 24]

    results = []

    print('\n' + '='*80)
    print('Testing different windows and forward periods')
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

                        # 标记显著性
                        sig = "***" if result['p'] < 0.01 else "**" if result['p'] < 0.05 else "*" if result['p'] < 0.1 else ""
                        print(f'  f{fwd_p:2d}h: IC={result["ic"]:+.4f} IR={result["ir"]:+.4f} p={result["p"]:.4f} {sig}')

    # 汇总表
    print('\n' + '='*80)
    print('SUMMARY TABLE')
    print('='*80)

    df_results = pd.DataFrame(results)
    if len(df_results) > 0:
        # 创建透视表
        pivot = df_results.pivot_table(
            values=['ic', 'ir', 'p'],
            index='window',
            columns='fwd_period',
            aggfunc='first'
        )

        print('\nIC values:')
        print(pivot['ic'].to_string())

        print('\nIR values:')
        print(pivot['ir'].to_string())

        print('\np-values:')
        print(pivot['p'].to_string())

        # 找最佳组合
        df_results['abs_ic'] = df_results['ic'].abs()
        best = df_results.loc[df_results['abs_ic'].idxmax()]
        print(f'\nBest combination: Window={best["window"]}, Fwd={best["fwd_period"]}h')
        print(f'  IC={best["ic"]:+.4f}, IR={best["ir"]:+.4f}, p={best["p"]:.4f}')

        # 显著因子
        significant = df_results[df_results['p'] < 0.05]
        print(f'\nSignificant combinations (p<0.05): {len(significant)} / {len(df_results)}')
        for _, row in significant.iterrows():
            print(f'  Window={row["window"]}, Fwd={row["fwd_period"]}h: IC={row["ic"]:+.4f}, p={row["p"]:.4f}')


if __name__ == '__main__':
    main()
