"""
Sprint 5.2: Trend Quality Research

Base: MA20/100, Entry next open, Exit slow MA
Test:
1. MA distance filter
2. ADX filter
3. MA slope filter

Output:
- CAGR, Sharpe, MDD
- Monte Carlo: median, 95%, worst
- Trade contribution
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


def load_data():
    df = load('BTC-USDT-SWAP', '4H')
    return df[df.index >= '2020-01-01'].copy()


def calc_atr(df, period=14):
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def calc_adx(df, period=14):
    """计算 ADX"""
    high = df['high']
    low = df['low']
    close = df['close']

    plus_dm = high.diff()
    minus_dm = low.diff().abs() * -1

    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm > 0] = 0

    tr = pd.concat([high - low, abs(high - close.shift()), abs(low - close.shift())], axis=1).max(axis=1)
    atr = tr.rolling(period).mean()

    plus_di = 100 * (plus_dm.rolling(period).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(period).mean() / atr)

    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(period).mean()

    return adx


def run_backtest(df, filter_type='none', filter_value=0):
    """
    运行回测

    Args:
        filter_type: 'none', 'ma_distance', 'adx', 'ma_slope'
        filter_value: 过滤阈值
    """
    ma_fast = df['close'].rolling(20).mean()
    ma_slow = df['close'].rolling(100).mean()
    daily_ma = df['close'].rolling(200).mean()

    # 过滤指标
    if filter_type == 'adx':
        adx = calc_adx(df, 14)

    equity = 10000
    position = 0
    entry_price = 0
    trades = []

    for i in range(200, len(df)):
        price = df['close'].iloc[i]
        open_price = df['open'].iloc[i]

        # 检查退出
        if position > 0:
            pnl = (price - entry_price) / entry_price
            if price < ma_slow.iloc[i]:
                equity *= (1 + pnl * 0.5 * 4)  # 50% pos, 4x leverage
                equity *= 0.9993  # cost
                trades.append({'pnl': pnl, 'exit_idx': i})
                position = 0

        # 检查开仓
        if position == 0:
            if (ma_fast.iloc[i] > ma_slow.iloc[i] and
                ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
                price > daily_ma.iloc[i]):

                # 趋势过滤
                should_trade = True

                if filter_type == 'ma_distance':
                    # MA 距离过滤
                    ma_val = ma_slow.iloc[i]
                    distance = (price - ma_val) / ma_val if ma_val > 0 else 0
                    if distance < filter_value:
                        should_trade = False

                elif filter_type == 'adx':
                    # ADX 过滤
                    adx_val = adx.iloc[i]
                    if adx_val < filter_value:
                        should_trade = False

                elif filter_type == 'ma_slope':
                    # MA 斜率过滤
                    ma_val = ma_slow.iloc[i]
                    ma_prev = ma_slow.iloc[i - 10]  # 10 bars ago
                    slope = (ma_val - ma_prev) / ma_prev if ma_prev > 0 else 0
                    if slope < filter_value:
                        should_trade = False

                if should_trade:
                    entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                    position = 1
                    equity *= 0.9993  # cost

    return equity, trades


def monte_carlo_mdd(trades, n_simulations=10000):
    """蒙特卡洛 MDD"""
    returns = [t['pnl'] * 0.5 * 4 for t in trades]

    if not returns:
        return {'median': 0, 'p95': 0, 'worst': 0}

    simulated_mdds = []
    for _ in range(n_simulations):
        shuffled = np.random.permutation(returns)
        equity = 10000
        peak = equity
        max_dd = 0

        for ret in shuffled:
            equity *= (1 + ret)
            if equity > peak:
                peak = equity
            dd = (peak - equity) / peak
            if dd > max_dd:
                max_dd = dd

        simulated_mdds.append(max_dd * 100)

    return {
        'median': np.median(simulated_mdds),
        'p95': np.percentile(simulated_mdds, 95),
        'worst': np.max(simulated_mdds),
    }


def trade_contribution(trades):
    """交易贡献分析"""
    returns = [t['pnl'] * 0.5 * 4 for t in trades]
    total_return = sum(returns)

    if total_return <= 0:
        return {'top5_pct': 0, 'top10_pct': 0}

    sorted_returns = sorted(returns, reverse=True)

    top5 = sum(sorted_returns[:5])
    top10 = sum(sorted_returns[:10])

    return {
        'top5_pct': top5 / total_return * 100,
        'top10_pct': top10 / total_return * 100,
    }


def main():
    print("=" * 70)
    print("  Sprint 5.2: Trend Quality Research")
    print("=" * 70)
    print()

    df = load_data()
    print(f"Data: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}")
    print()

    # ── 基线：无过滤 ──
    print("=" * 70)
    print("  Baseline: No Filter")
    print("=" * 70)

    eq, trades = run_backtest(df)
    mc = monte_carlo_mdd(trades)
    contrib = trade_contribution(trades)

    print(f"Return: {(eq/10000-1)*100:.2f}%")
    print(f"Trades: {len(trades)}")
    print(f"Monte Carlo MDD: median={mc['median']:.1f}% | 95%={mc['p95']:.1f}% | worst={mc['worst']:.1f}%")
    print(f"Top 5 trades: {contrib['top5_pct']:.1f}% of profit")
    print(f"Top 10 trades: {contrib['top10_pct']:.1f}% of profit")

    # ── Filter A: MA Distance ──
    print()
    print("=" * 70)
    print("  Filter A: MA Distance")
    print("=" * 70)
    print()

    thresholds = [0.02, 0.05, 0.10]
    for threshold in thresholds:
        eq, trades = run_backtest(df, filter_type='ma_distance', filter_value=threshold)
        mc = monte_carlo_mdd(trades)
        contrib = trade_contribution(trades)

        print(f"MA Distance > {threshold*100:.0f}%:")
        print(f"  Return: {(eq/10000-1)*100:.2f}% | Trades: {len(trades)}")
        print(f"  MC MDD: median={mc['median']:.1f}% | 95%={mc['p95']:.1f}%")
        print(f"  Top 5: {contrib['top5_pct']:.1f}% | Top 10: {contrib['top10_pct']:.1f}%")
        print()

    # ── Filter B: ADX ──
    print("=" * 70)
    print("  Filter B: ADX Filter")
    print("=" * 70)
    print()

    adx_thresholds = [15, 20, 25]
    for threshold in adx_thresholds:
        eq, trades = run_backtest(df, filter_type='adx', filter_value=threshold)
        mc = monte_carlo_mdd(trades)
        contrib = trade_contribution(trades)

        print(f"ADX > {threshold}:")
        print(f"  Return: {(eq/10000-1)*100:.2f}% | Trades: {len(trades)}")
        print(f"  MC MDD: median={mc['median']:.1f}% | 95%={mc['p95']:.1f}%")
        print(f"  Top 5: {contrib['top5_pct']:.1f}% | Top 10: {contrib['top10_pct']:.1f}%")
        print()

    # ── Filter C: MA Slope ──
    print("=" * 70)
    print("  Filter C: MA Slope")
    print("=" * 70)
    print()

    slope_thresholds = [0.0, 0.02, 0.05]
    for threshold in slope_thresholds:
        eq, trades = run_backtest(df, filter_type='ma_slope', filter_value=threshold)
        mc = monte_carlo_mdd(trades)
        contrib = trade_contribution(trades)

        print(f"MA Slope > {threshold*100:.0f}%:")
        print(f"  Return: {(eq/10000-1)*100:.2f}% | Trades: {len(trades)}")
        print(f"  MC MDD: median={mc['median']:.1f}% | 95%={mc['p95']:.1f}%")
        print(f"  Top 5: {contrib['top5_pct']:.1f}% | Top 10: {contrib['top10_pct']:.1f}%")
        print()

    print("=" * 70)
    print("  Sprint 5.2 Complete")
    print("=" * 70)


if __name__ == '__main__':
    main()
