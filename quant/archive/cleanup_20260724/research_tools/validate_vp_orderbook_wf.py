"""
VP因子Orderbook验证 — Walk-Forward + 分位收益 + 回测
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
    """计算orderbook VP因子"""
    results = []
    df_min = df.resample('1min').last().dropna()

    for i in range(window, len(df_min), step):
        window_data = df_min.iloc[i-window:i]
        current = df_min.iloc[i]
        current_price = current['last_price']

        # imbalance因子
        imbalance_mean = window_data['imbalance'].mean()

        # buy_ratio因子
        buy_ratio_mean = window_data['buy_ratio'].mean()

        # poc_distance
        bid_wall_mean = window_data['bid_wall_20'].mean()
        ask_wall_mean = window_data['ask_wall_20'].mean()
        poc_price = (bid_wall_mean + ask_wall_mean) / 2
        poc_distance = (current_price - poc_price) / poc_price

        results.append({
            'ts': df_min.index[i],
            'current_price': current_price,
            'imbalance': imbalance_mean,
            'buy_ratio': buy_ratio_mean,
            'poc_distance': poc_distance,
        })

    return pd.DataFrame(results).set_index('ts')


def walk_forward_test(vp, fwd_ret, factor_col, window_size=500, step=200):
    """Walk-Forward验证"""
    results = []

    for i in range(window_size, len(vp) - window_size, step):
        # 样本内
        is_start = i - window_size
        is_end = i
        is_data = vp.iloc[is_start:is_end]

        # 样本外
        oos_start = i
        oos_end = min(i + window_size, len(vp))
        oos_data = vp.iloc[oos_start:oos_end]

        if len(is_data) < 100 or len(oos_data) < 50:
            continue

        # 对齐
        common_is = is_data.index.intersection(fwd_ret.index)
        common_oos = oos_data.index.intersection(fwd_ret.index)

        if len(common_is) < 50 or len(common_oos) < 25:
            continue

        # IC
        is_ic, _ = stats.spearmanr(is_data.loc[common_is, factor_col], fwd_ret.loc[common_is])
        oos_ic, oos_p = stats.spearmanr(oos_data.loc[common_oos, factor_col], fwd_ret.loc[common_oos])

        results.append({
            'is_start': is_data.index[0],
            'oos_start': oos_data.index[0],
            'is_ic': is_ic,
            'oos_ic': oos_ic,
            'oos_p': oos_p,
        })

    return pd.DataFrame(results)


def quintile_analysis(vp, fwd_ret, factor_col, n_quantiles=5):
    """分位收益分析"""
    df = pd.DataFrame({'factor': vp[factor_col], 'fwd_ret': fwd_ret}).dropna()
    if len(df) < 100:
        return None

    try:
        df['q'] = pd.qcut(df['factor'], n_quantiles, labels=False, duplicates='drop')
    except:
        return None

    q_stats = df.groupby('q').agg(
        avg_factor=('factor', 'mean'),
        avg_return=('fwd_ret', 'mean'),
        count=('fwd_ret', 'count'),
        win_rate=('fwd_ret', lambda x: (x > 0).mean()),
    ).reset_index()

    # 单调性
    returns = q_stats['avg_return'].values
    monotonic = all(returns[i] <= returns[i+1] for i in range(len(returns)-1)) or \
               all(returns[i] >= returns[i+1] for i in range(len(returns)-1))

    # 多空收益
    long_short = returns[-1] - returns[0]

    return {
        'quintiles': q_stats.to_dict('records'),
        'monotonic': monotonic,
        'long_short': long_short,
    }


def run_backtest(vp, fwd_ret, factor_col, threshold=0, holding_period=10,
                 fee=0.0007, initial_capital=10000):
    """原型回测"""
    # 信号: factor < threshold → 做多, factor > -threshold → 做空
    signals = pd.Series(0, index=vp.index)
    signals[vp[factor_col] < -abs(threshold)] = 1  # 做多
    signals[vp[factor_col] > abs(threshold)] = -1  # 做空

    capital = initial_capital
    position = 0
    entry_price = 0
    entry_time = None
    trades = []

    for i in range(len(vp)):
        current_time = vp.index[i]
        current_price = vp['current_price'].iloc[i]

        # 检查平仓
        if position != 0 and entry_time is not None:
            minutes_held = (current_time - entry_time).total_seconds() / 60
            if minutes_held >= holding_period:
                if position == 1:
                    pnl = (current_price - entry_price) / entry_price
                else:
                    pnl = (entry_price - current_price) / entry_price

                pnl -= fee
                capital *= (1 + pnl)
                trades.append({
                    'entry_time': entry_time,
                    'exit_time': current_time,
                    'direction': 'long' if position == 1 else 'short',
                    'entry_price': entry_price,
                    'exit_price': current_price,
                    'pnl': pnl,
                    'capital': capital,
                })
                position = 0
                entry_time = None

        # 检查入场
        if position == 0:
            sig = signals.iloc[i]
            if sig != 0:
                position = sig
                entry_price = current_price
                entry_time = current_time

    # 统计
    if len(trades) == 0:
        return None

    trades_df = pd.DataFrame(trades)
    total_return = (capital - initial_capital) / initial_capital
    win_rate = (trades_df['pnl'] > 0).mean()
    avg_pnl = trades_df['pnl'].mean()
    max_drawdown = 0
    peak = initial_capital
    for t in trades_df['capital']:
        if t > peak:
            peak = t
        dd = (peak - t) / peak
        if dd > max_drawdown:
            max_drawdown = dd

    return {
        'total_return': total_return,
        'n_trades': len(trades_df),
        'win_rate': win_rate,
        'avg_pnl': avg_pnl,
        'max_drawdown': max_drawdown,
    }


def main():
    print('='*80)
    print('VP FACTOR — ORDERBOOK DEEP VALIDATION')
    print('='*80)

    # 加载数据
    symbol = 'BTC/USDT:USDT'
    print(f'\nLoading {symbol} orderbook data...')
    df = load_orderbook(symbol)
    print(f'Data: {len(df)} rows')

    # 计算VP因子
    print('\nComputing orderbook VP factors...')
    vp = compute_orderbook_vp(df, window=60, step=5)
    print(f'VP computed: {len(vp)} rows')

    # 计算未来收益
    fwd_5m = vp['current_price'].shift(-5) / vp['current_price'] - 1
    fwd_10m = vp['current_price'].shift(-10) / vp['current_price'] - 1

    # 测试imbalance和buy_ratio
    factors = ['imbalance', 'buy_ratio']

    for factor in factors:
        print(f'\n{"="*80}')
        print(f'FACTOR: {factor}')
        print('='*80)

        # Walk-Forward
        print('\n--- Walk-Forward (5m) ---')
        wf = walk_forward_test(vp, fwd_5m, factor, window_size=500, step=200)
        if len(wf) > 0:
            print(f'Windows: {len(wf)}')
            oos_positive = (wf['oos_ic'] < 0).sum()  # 负IC是好的（均值回归）
            oos_significant = (wf['oos_p'] < 0.05).sum()
            print(f'OOS IC < 0: {oos_positive}/{len(wf)} ({oos_positive/len(wf)*100:.1f}%)')
            print(f'OOS significant: {oos_significant}/{len(wf)} ({oos_significant/len(wf)*100:.1f}%)')
            print(f'OOS IC mean: {wf["oos_ic"].mean():+.4f}')
            print(f'OOS IC std: {wf["oos_ic"].std():.4f}')

        # 分位收益
        print('\n--- Quintile Analysis (5m) ---')
        qa = quintile_analysis(vp, fwd_5m, factor)
        if qa:
            print(f'Monotonic: {"✓" if qa["monotonic"] else "✗"}')
            print(f'Long-Short Return: {qa["long_short"]:+.4f}')
            for q in qa['quintiles']:
                print(f'  Q{q["q"]+1}: factor={q["avg_factor"]:+.4f} ret={q["avg_return"]:+.4f} n={q["count"]:.0f} WR={q["win_rate"]:.1%}')

        # 回测
        print('\n--- Backtest ---')
        for threshold in [0, 0.5, 1.0]:
            for holding in [5, 10, 15]:
                result = run_backtest(vp, fwd_5m, factor, threshold=threshold, holding_period=holding)
                if result and result['n_trades'] > 10:
                    print(f'  th={threshold:.1f} h={holding:2d}m: '
                          f'Ret={result["total_return"]:+.2%} '
                          f'WR={result["win_rate"]:.1%} '
                          f'MDD={result["max_drawdown"]:.2%} '
                          f'N={result["n_trades"]}')


if __name__ == '__main__':
    main()
