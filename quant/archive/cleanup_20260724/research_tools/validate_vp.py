"""
VP因子验证 — IC, IR, 分位收益
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from scipy import stats
from research.features.vp import compute_all


def load_data(symbol='BTC-USDT-SWAP', bar='1H'):
    """加载OHLCV数据"""
    # 使用clean_data.db
    con = sqlite3.connect('D:/XNLH/data/clean_data.db')
    try:
        # 查看表结构
        tables = con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        print(f"  Tables: {[t[0] for t in tables]}")

        # 使用正确的表名和字段
        df = pd.read_sql(f"""
            SELECT ts, open, high, low, close, volume
            FROM ohlc_1h
            WHERE symbol='{symbol}'
            ORDER BY ts
        """, con)
    except Exception as e:
        print(f"  Error with clean_data.db: {e}")
        # 尝试使用market_data.duckdb
        con.close()
        con = sqlite3.connect('D:/XNLH/data/market_data.duckdb')
        df = pd.read_sql(f"""
            SELECT ts, open, high, low, close, vol as volume
            FROM klines
            WHERE bar='{bar}' AND inst_id='{symbol}'
            ORDER BY ts
        """, con)

    con.close()

    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    return df


def compute_forward_returns(close: pd.Series, periods: list = [6, 12, 24]) -> pd.DataFrame:
    """计算未来收益"""
    fwd = pd.DataFrame(index=close.index)
    for p in periods:
        fwd[f'fwd_{p}h'] = close.shift(-p) / close - 1
    return fwd


def validate_factor(factor_vals, fwd_ret, name):
    """验证单个因子: IC, IR, 分位收益"""
    df = pd.DataFrame({'factor': factor_vals, 'fwd_ret': fwd_ret}).dropna()

    if len(df) < 200:
        return None

    # IC
    ic, p = stats.spearmanr(df['factor'], df['fwd_ret'])

    # IR (IC均值 / IC标准差，用滚动窗口计算)
    rolling_ics = []
    window = 100
    for i in range(window, len(df)):
        chunk = df.iloc[i-window:i]
        if len(chunk) >= 50:
            ric, _ = stats.spearmanr(chunk['factor'], chunk['fwd_ret'])
            rolling_ics.append(ric)

    if rolling_ics:
        ic_mean = np.mean(rolling_ics)
        ic_std = np.std(rolling_ics)
        ir = ic_mean / ic_std if ic_std > 0 else 0
    else:
        ic_mean = ic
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
        'name': name,
        'obs': len(df),
        'ic': ic,
        'p': p,
        'ir': ir,
        'spread': spread,
        'monotonic': monotonic,
    }


def main():
    print('='*70)
    print('VP FACTOR VALIDATION')
    print('='*70)

    # 加载数据（只测试BTC，减少计算量）
    symbols = ['BTC-USDT-SWAP']
    windows = [48]  # 只测试一个窗口
    fwd_periods = [6, 12, 24]  # 测试多个预测周期

    results = []

    for symbol in symbols:
        print(f'\n--- {symbol} ---')
        df = load_data(symbol)
        print(f'  Data loaded: {len(df)} rows')
        fwd = compute_forward_returns(df['close'], fwd_periods)

        for window in windows:
            print(f'\n  Window: {window} bars')

            # 计算VP因子（使用优化参数）
            print('  Computing VP factors...')
            vp = compute_all(df, window=window, n_bins=20, step=6)
            print(f'  VP computed: {len(vp)} rows')

            # 对齐数据
            for fwd_p in fwd_periods:
                factor_col = ['poc_distance', 'va_position', 'vp_skew', 'vp_concentration']
                fwd_col = f'fwd_{fwd_p}h'

                for fc in factor_col:
                    if fc in vp.columns and fwd_col in fwd.columns:
                        # 对齐时间索引
                        common_idx = vp.index.intersection(fwd.index)
                        if len(common_idx) > 200:
                            result = validate_factor(
                                vp.loc[common_idx, fc],
                                fwd.loc[common_idx, fwd_col],
                                f'{symbol}_{fc}_w{window}_f{fwd_p}'
                            )
                            if result:
                                result['symbol'] = symbol
                                result['window'] = window
                                result['fwd_period'] = fwd_p
                                result['factor'] = fc
                                results.append(result)

                                # 打印结果
                                ic_str = f"IC={result['ic']:+.4f}"
                                ir_str = f"IR={result['ir']:+.4f}"
                                p_str = f"p={result['p']:.4f}"
                                mono_str = "✓mono" if result['monotonic'] else ""
                                print(f'    {fc:20s} f{fwd_p:2d}h: {ic_str} {ir_str} {p_str} {mono_str}')

    # 汇总
    print('\n' + '='*70)
    print('SUMMARY — Top Factors by |IC|')
    print('='*70)

    df_results = pd.DataFrame(results)
    if len(df_results) > 0:
        df_results['abs_ic'] = df_results['ic'].abs()
        df_results = df_results.sort_values('abs_ic', ascending=False)

        print(f'\n{"Factor":<35s} {"IC":>8s} {"IR":>8s} {"p":>8s} {"Spread":>8s} {"Mono":>5s}')
        print('-'*75)

        for _, row in df_results.head(20).iterrows():
            print(f'{row["name"]:<35s} {row["ic"]:>+8.4f} {row["ir"]:>+8.4f} {row["p"]:>8.4f} {row["spread"]:>+8.4f} {"✓" if row["monotonic"] else "":>5s}')

        # 统计显著的因子
        significant = df_results[df_results['p'] < 0.05]
        print(f'\nSignificant factors (p<0.05): {len(significant)} / {len(df_results)}')

        # IC>0.03的因子
        strong = df_results[df_results['abs_ic'] > 0.03]
        print(f'Strong factors (|IC|>0.03): {len(strong)} / {len(df_results)}')


if __name__ == '__main__':
    main()
