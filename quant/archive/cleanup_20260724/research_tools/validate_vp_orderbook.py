"""
VP因子 — 使用Orderbook数据计算小级别VP
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from scipy import stats


def load_orderbook(symbol='BTC/USDT:USDT'):
    """加载orderbook数据"""
    con = sqlite3.connect('D:/XNLH/data/orderbook_local.db')
    df = pd.read_sql(f"""
        SELECT timestamp, last_price, bid, ask, spread,
               bid_wall_20, ask_wall_20, imbalance,
               buy_vol_50, sell_vol_50, buy_ratio,
               open_1h, high_1h, low_1h, close_1h, vol_1h
        FROM snapshots
        WHERE symbol='{symbol}'
        ORDER BY timestamp
    """, con)
    con.close()

    df['timestamp'] = pd.to_datetime(df['timestamp'], format='ISO8601')
    df = df.set_index('timestamp')
    return df


def compute_orderbook_vp(df, window=60, step=5):
    """
    使用orderbook数据计算VP因子

    核心思路:
    - 使用bid_wall_20和ask_wall_20作为"挂单分布"
    - 计算价格相对于挂单壁的位置
    - 使用imbalance和buy_ratio作为买卖力量指标

    Args:
        df: orderbook数据
        window: 计算窗口（分钟）
        step: 计算步长（分钟）
    """
    results = []

    # 按分钟重采样
    df_min = df.resample('1min').last().dropna()

    for i in range(window, len(df_min), step):
        window_data = df_min.iloc[i-window:i]
        current = df_min.iloc[i]

        # 当前价格
        current_price = current['last_price']

        # 计算价格相对于bid_wall_20和ask_wall_20的位置
        bid_wall_mean = window_data['bid_wall_20'].mean()
        ask_wall_mean = window_data['ask_wall_20'].mean()

        # 价格在挂单壁之间的位置 (0=bid_wall, 1=ask_wall)
        if ask_wall_mean != bid_wall_mean:
            wall_position = (current_price - bid_wall_mean) / (ask_wall_mean - bid_wall_mean)
        else:
            wall_position = 0.5

        # POC距离 (用bid_wall_20作为"支撑"，ask_wall_20作为"阻力")
        poc_price = (bid_wall_mean + ask_wall_mean) / 2
        poc_distance = (current_price - poc_price) / poc_price

        # 买卖不平衡因子
        imbalance_mean = window_data['imbalance'].mean()
        buy_ratio_mean = window_data['buy_ratio'].mean()

        # 价格相对于近期高低点的位置
        recent_high = window_data['high_1h'].max()
        recent_low = window_data['low_1h'].min()
        if recent_high != recent_low:
            range_position = (current_price - recent_low) / (recent_high - recent_low)
        else:
            range_position = 0.5

        # 成交量加权价格 (VWAP)
        vol_1h_mean = window_data['vol_1h'].mean()
        vwap = window_data['close_1h'].mean()

        # 价格相对于VWAP的位置
        if vwap != 0:
            vwap_distance = (current_price - vwap) / vwap
        else:
            vwap_distance = 0

        results.append({
            'ts': df_min.index[i],
            'current_price': current_price,
            'wall_position': wall_position,
            'poc_distance': poc_distance,
            'imbalance': imbalance_mean,
            'buy_ratio': buy_ratio_mean,
            'range_position': range_position,
            'vwap_distance': vwap_distance,
        })

    return pd.DataFrame(results).set_index('ts')


def compute_forward_returns(prices, periods=[5, 10, 15, 30]):
    """计算未来收益"""
    fwd = pd.DataFrame(index=prices.index)
    for p in periods:
        fwd[f'fwd_{p}m'] = prices.shift(-p) / prices - 1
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


def main():
    print('='*80)
    print('VP FACTOR — ORDERBOOK DATA (Small Timeframe)')
    print('='*80)

    # 加载orderbook数据
    symbol = 'BTC/USDT:USDT'
    print(f'\nLoading {symbol} orderbook data...')
    df = load_orderbook(symbol)
    print(f'Data: {len(df)} rows')

    # 计算VP因子
    print('\nComputing orderbook VP factors...')
    vp = compute_orderbook_vp(df, window=60, step=5)
    print(f'VP computed: {len(vp)} rows')

    # 计算未来收益
    fwd = compute_forward_returns(vp['current_price'], [5, 10, 15, 30])

    # 验证因子
    factor_cols = ['wall_position', 'poc_distance', 'imbalance', 'buy_ratio',
                   'range_position', 'vwap_distance']
    fwd_periods = [5, 10, 15, 30]

    results = []

    print('\n' + '='*80)
    print('IC/IR TEST')
    print('='*80)

    for fc in factor_cols:
        if fc not in vp.columns:
            continue

        print(f'\n{fc}:')
        for fp in fwd_periods:
            fwd_col = f'fwd_{fp}m'
            if fwd_col in fwd.columns:
                common_idx = vp.index.intersection(fwd.index)
                if len(common_idx) > 100:
                    result = validate_factor(
                        vp.loc[common_idx, fc],
                        fwd.loc[common_idx, fwd_col],
                        f'{fc}_f{fp}m'
                    )
                    if result:
                        result['factor'] = fc
                        result['fwd_period'] = fp
                        results.append(result)

                        sig = "***" if result['p'] < 0.01 else "**" if result['p'] < 0.05 else "*" if result['p'] < 0.1 else ""
                        print(f'  f{fp:2d}m: IC={result["ic"]:+.4f} IR={result["ir"]:+.4f} p={result["p"]:.4f} {sig}')

    # 汇总
    print('\n' + '='*80)
    print('SUMMARY')
    print('='*80)

    df_results = pd.DataFrame(results)
    if len(df_results) > 0:
        df_results['abs_ic'] = df_results['ic'].abs()
        df_results = df_results.sort_values('abs_ic', ascending=False)

        print('\nTop factors by |IC|:')
        print(f'{"Factor":<25s} {"Fwd":>5s} {"IC":>8s} {"IR":>8s} {"p":>8s}')
        print('-'*50)

        for _, row in df_results.head(15).iterrows():
            sig = "***" if row['p'] < 0.01 else "**" if row['p'] < 0.05 else "*" if row['p'] < 0.1 else ""
            print(f'{row["factor"]:<25s} {row["fwd_period"]:>5d}m {row["ic"]:>+8.4f} {row["ir"]:>+8.4f} {row["p"]:>8.4f} {sig}')

        # 显著因子
        significant = df_results[df_results['p'] < 0.05]
        print(f'\nSignificant factors (p<0.05): {len(significant)} / {len(df_results)}')


if __name__ == '__main__':
    main()
