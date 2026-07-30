"""
VP因子原型回测 — 测试实际交易效果
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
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


def run_backtest(df, window=48, entry_threshold=0.8, exit_threshold=0.2,
                 holding_period=6, fee=0.0007, initial_capital=10000):
    """
    VP原型回测

    策略逻辑:
    - 当va_position < exit_threshold (价格在价值区间低位) → 做多
    - 当va_position > entry_threshold (价格在价值区间高位) → 做空
    - 持有holding_period小时后平仓

    Args:
        df: OHLCV数据
        window: VP计算窗口
        entry_threshold: 入场阈值
        exit_threshold: 出场阈值
        holding_period: 持仓周期（小时）
        fee: 手续费
        initial_capital: 初始资金
    """
    # 计算VP因子
    vp = compute_all(df, window=window, n_bins=20, step=1)

    # 对齐数据
    common_idx = vp.index.intersection(df.index)
    vp = vp.loc[common_idx]
    prices = df.loc[common_idx, 'close']

    # 初始化
    capital = initial_capital
    position = 0  # 1=多头, -1=空头, 0=无仓位
    entry_price = 0
    entry_time = None
    trades = []
    equity_curve = [initial_capital]

    for i in range(len(vp)):
        current_time = vp.index[i]
        current_price = prices.iloc[i]
        va_pos = vp['va_position'].iloc[i]

        # 检查是否需要平仓
        if position != 0 and entry_time is not None:
            hours_held = (current_time - entry_time).total_seconds() / 3600
            if hours_held >= holding_period:
                # 平仓
                if position == 1:  # 多头平仓
                    pnl = (current_price - entry_price) / entry_price
                else:  # 空头平仓
                    pnl = (entry_price - current_price) / entry_price

                pnl -= fee  # 扣除手续费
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

        # 检查入场信号
        if position == 0:
            if va_pos < exit_threshold:  # 价格在价值区间低位 → 做多
                position = 1
                entry_price = current_price
                entry_time = current_time
            elif va_pos > entry_threshold:  # 价格在价值区间高位 → 做空
                position = -1
                entry_price = current_price
                entry_time = current_time

        equity_curve.append(capital)

    # 统计
    if len(trades) == 0:
        return None

    trades_df = pd.DataFrame(trades)
    total_return = (capital - initial_capital) / initial_capital
    n_trades = len(trades_df)
    win_rate = (trades_df['pnl'] > 0).mean()
    avg_pnl = trades_df['pnl'].mean()
    max_drawdown = 0
    peak = initial_capital
    for eq in equity_curve:
        if eq > peak:
            peak = eq
        dd = (peak - eq) / peak
        if dd > max_drawdown:
            max_drawdown = dd

    # 盈亏比
    wins = trades_df[trades_df['pnl'] > 0]['pnl']
    losses = trades_df[trades_df['pnl'] < 0]['pnl']
    profit_factor = wins.sum() / abs(losses.sum()) if len(losses) > 0 else float('inf')

    return {
        'total_return': total_return,
        'n_trades': n_trades,
        'win_rate': win_rate,
        'avg_pnl': avg_pnl,
        'max_drawdown': max_drawdown,
        'profit_factor': profit_factor,
        'sharpe': avg_pnl / trades_df['pnl'].std() * np.sqrt(365 * 24 / holding_period) if trades_df['pnl'].std() > 0 else 0,
    }


def main():
    print('='*80)
    print('VP FACTOR PROTOTYPE BACKTEST')
    print('='*80)

    # 测试BTC和ETH
    symbols = ['BTC-USDT-SWAP', 'ETH-USDT-SWAP']
    windows = [24, 36, 48]
    holding_periods = [6, 12, 24]

    results = []

    for symbol in symbols:
        print(f'\n--- {symbol} ---')
        df = load_data(symbol)
        print(f'Data: {len(df)} rows')

        for window in windows:
            for holding_period in holding_periods:
                result = run_backtest(
                    df, window=window,
                    entry_threshold=0.8, exit_threshold=0.2,
                    holding_period=holding_period
                )
                if result:
                    result['symbol'] = symbol
                    result['window'] = window
                    result['holding_period'] = holding_period
                    results.append(result)

                    print(f'  w{window:2d} h{holding_period:2d}: '
                          f'Ret={result["total_return"]:+.2%} '
                          f'WR={result["win_rate"]:.1%} '
                          f'PF={result["profit_factor"]:.2f} '
                          f'MDD={result["max_drawdown"]:.2%} '
                          f'N={result["n_trades"]}')

    # 汇总
    print('\n' + '='*80)
    print('SUMMARY')
    print('='*80)

    df_results = pd.DataFrame(results)
    if len(df_results) > 0:
        # 找最佳组合
        df_results['score'] = df_results['total_return'] / (df_results['max_drawdown'] + 0.01)
        best = df_results.loc[df_results['score'].idxmax()]

        print(f'\nBest combination:')
        print(f'  Symbol: {best["symbol"]}')
        print(f'  Window: {best["window"]}')
        print(f'  Holding: {best["holding_period"]}h')
        print(f'  Return: {best["total_return"]:+.2%}')
        print(f'  Win Rate: {best["win_rate"]:.1%}')
        print(f'  Profit Factor: {best["profit_factor"]:.2f}')
        print(f'  Max Drawdown: {best["max_drawdown"]:.2%}')
        print(f'  Sharpe: {best["sharpe"]:.2f}')
        print(f'  Trades: {best["n_trades"]}')


if __name__ == '__main__':
    main()
