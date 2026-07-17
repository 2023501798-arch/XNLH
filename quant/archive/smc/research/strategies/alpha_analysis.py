"""
Sprint 7: Alpha Analysis

1. Trade attribution (top 5/10/20)
2. Market regime analysis
3. Holding period distribution
4. QQQ MA parameter family
5. Long-only vs Long/Cash
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


def load_data(symbol, timeframe, start='2020-01-01'):
    df = load(symbol, timeframe)
    return df[df.index >= start].copy()


def calc_atr(df, period=14):
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def strategy_trend(df, fast=20, slow=100, use_slope=True, long_only=False):
    """趋势策略"""
    ma_fast = df['close'].rolling(fast).mean()
    ma_slow = df['close'].rolling(slow).mean()
    daily_ma = df['close'].rolling(200).mean()

    equity = 10000
    position = 0  # 0=空仓, 1=多, -1=空
    entry_price = 0
    trades = []
    equity_curve = pd.Series(dtype=float)

    for i in range(max(slow, 200), len(df)):
        price = df['close'].iloc[i]

        # 退出
        if position != 0:
            pnl = (price - entry_price) / entry_price * position

            # MA 退出
            if (position == 1 and price < ma_slow.iloc[i]) or \
               (position == -1 and price > ma_slow.iloc[i]):
                equity *= (1 + pnl * 0.5 * 4)  # 50% pos, 4x leverage
                equity *= 0.9993  # cost
                trades.append({
                    'pnl': pnl,
                    'direction': 'long' if position == 1 else 'short',
                    'entry_idx': entry_idx,
                    'exit_idx': i,
                    'entry_price': entry_price,
                    'exit_price': price,
                })
                position = 0

        # 入场
        if position == 0:
            # MA slope filter
            if use_slope:
                ma_val = ma_slow.iloc[i]
                ma_prev = ma_slow.iloc[i - 10]
                slope = (ma_val - ma_prev) / ma_prev if ma_prev > 0 else 0
                if slope <= 0:
                    continue

            # 做多条件
            if (ma_fast.iloc[i] > ma_slow.iloc[i] and
                ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
                price > daily_ma.iloc[i]):
                entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                entry_idx = i
                position = 1
                equity *= 0.9993

            # 做空条件（如果不是 long_only）
            elif not long_only and \
                 (ma_fast.iloc[i] < ma_slow.iloc[i] and
                  ma_fast.iloc[i-1] >= ma_slow.iloc[i-1] and
                  price < daily_ma.iloc[i]):
                entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                entry_idx = i
                position = -1
                equity *= 0.9993

        equity_curve[df.index[i]] = equity

    return equity_curve, trades


def trade_attribution(trades):
    """交易归因分析"""
    if not trades:
        return {}

    pnls = [t['pnl'] * 0.5 * 4 for t in trades]  # 实际收益
    total_pnl = sum(pnls)

    # 排序
    sorted_pnls = sorted(pnls, reverse=True)

    # Top N 贡献
    top5 = sum(sorted_pnls[:5]) if len(sorted_pnls) >= 5 else sum(sorted_pnls)
    top10 = sum(sorted_pnls[:10]) if len(sorted_pnls) >= 10 else sum(sorted_pnls)
    top20 = sum(sorted_pnls[:20]) if len(sorted_pnls) >= 20 else sum(sorted_pnls)

    return {
        'total_trades': len(trades),
        'total_pnl': total_pnl,
        'top5': top5,
        'top10': top10,
        'top20': top20,
        'top5_pct': top5 / total_pnl * 100 if total_pnl > 0 else 0,
        'top10_pct': top10 / total_pnl * 100 if total_pnl > 0 else 0,
        'top20_pct': top20 / total_pnl * 100 if total_pnl > 0 else 0,
    }


def market_regime_analysis(df, trades):
    """市场状态分析"""
    # 简单状态划分：用 MA200 判断
    ma200 = df['close'].rolling(200).mean()

    regimes = {'bull': [], 'bear': [], 'sideways': []}

    for t in trades:
        entry_idx = t.get('entry_idx', 0)
        if entry_idx >= len(df) or entry_idx < 200:
            continue

        price = df['close'].iloc[entry_idx]
        ma = ma200.iloc[entry_idx]

        if ma == 0:
            continue

        distance = (price - ma) / ma

        if distance > 0.05:
            regime = 'bull'
        elif distance < -0.05:
            regime = 'bear'
        else:
            regime = 'sideways'

        regimes[regime].append(t['pnl'] * 0.5 * 4)

    return {
        'bull': {
            'count': len(regimes['bull']),
            'return': sum(regimes['bull']) * 100,
            'avg': np.mean(regimes['bull']) * 100 if regimes['bull'] else 0,
        },
        'bear': {
            'count': len(regimes['bear']),
            'return': sum(regimes['bear']) * 100,
            'avg': np.mean(regimes['bear']) * 100 if regimes['bear'] else 0,
        },
        'sideways': {
            'count': len(regimes['sideways']),
            'return': sum(regimes['sideways']) * 100,
            'avg': np.mean(regimes['sideways']) * 100 if regimes['sideways'] else 0,
        },
    }


def holding_period_distribution(trades):
    """持仓时间分布"""
    if not trades:
        return {}

    periods = []
    for t in trades:
        entry_idx = t.get('entry_idx', 0)
        exit_idx = t.get('exit_idx', 0)
        if entry_idx > 0 and exit_idx > entry_idx:
            bars = exit_idx - entry_idx
            hours = bars * 4  # 4H bars
            periods.append(hours)

    if not periods:
        return {}

    return {
        'mean': np.mean(periods),
        'median': np.median(periods),
        'min': min(periods),
        'max': max(periods),
        'p25': np.percentile(periods, 25),
        'p75': np.percentile(periods, 75),
    }


def main():
    print("=" * 70)
    print("  Sprint 7: Alpha Analysis")
    print("=" * 70)
    print()

    # ── BTC 分析 ──
    df = load_data('BTC-USDT-SWAP', '4H', '2020-01-01')
    print(f"BTC Data: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}")
    print()

    # 运行策略
    eq, trades = strategy_trend(df)

    # 1. 交易归因
    print("=" * 70)
    print("  1. Trade Attribution")
    print("=" * 70)
    print()

    attr = trade_attribution(trades)
    print(f"Total trades: {attr['total_trades']}")
    print(f"Total PnL: {attr['total_pnl']*100:.2f}%")
    print()
    print(f"Top 5 trades:  {attr['top5']*100:.2f}% ({attr['top5_pct']:.1f}% of total)")
    print(f"Top 10 trades: {attr['top10']*100:.2f}% ({attr['top10_pct']:.1f}% of total)")
    print(f"Top 20 trades: {attr['top20']*100:.2f}% ({attr['top20_pct']:.1f}% of total)")

    # 2. 市场状态分析
    print()
    print("=" * 70)
    print("  2. Market Regime Analysis")
    print("=" * 70)
    print()

    regimes = market_regime_analysis(df, trades)
    print(f"{'Regime':<12} {'Trades':>8} {'Return':>10} {'Avg/Trade':>10}")
    print("-" * 45)
    for regime, data in regimes.items():
        print(f"{regime:<12} {data['count']:>8} {data['return']:>9.2f}% {data['avg']:>9.2f}%")

    # 3. 持仓时间分布
    print()
    print("=" * 70)
    print("  3. Holding Period Distribution")
    print("=" * 70)
    print()

    hold = holding_period_distribution(trades)
    print(f"Mean:   {hold['mean']:.0f} hours ({hold['mean']/24:.1f} days)")
    print(f"Median: {hold['median']:.0f} hours ({hold['median']/24:.1f} days)")
    print(f"Min:    {hold['min']:.0f} hours")
    print(f"Max:    {hold['max']:.0f} hours ({hold['max']/24:.1f} days)")
    print(f"25th:   {hold['p25']:.0f} hours")
    print(f"75th:   {hold['p75']:.0f} hours")

    # 4. QQQ MA 参数测试
    print()
    print("=" * 70)
    print("  4. QQQ MA Parameter Family")
    print("=" * 70)
    print()

    df_qqq = load_data('QQQ-USDT-SWAP', '1D', '2020-01-01')
    print(f"QQQ Data: {len(df_qqq)} bars")
    print()

    fast_params = [5, 10, 20]
    slow_params = [50, 100, 200]

    print(f"{'Fast':>6} {'Slow':>6} {'Return':>8} {'Trades':>8} {'Sharpe':>8}")
    print("-" * 40)

    for fast in fast_params:
        for slow in slow_params:
            if fast >= slow:
                continue
            eq, trades = strategy_trend(df_qqq, fast=fast, slow=slow, use_slope=False)
            returns = eq.pct_change().dropna()
            total_ret = (eq.iloc[-1] / eq.iloc[0] - 1) if len(eq) > 0 else 0
            vol = returns.std() * np.sqrt(252)
            sharpe = (total_ret / (len(returns)/252)) / vol if vol > 0 else 0
            print(f"{fast:>6} {slow:>6} {total_ret*100:>7.2f}% {len(trades):>8} {sharpe:>8.2f}")

    # 5. Long-only vs Long/Cash
    print()
    print("=" * 70)
    print("  5. Long-only vs Long/Cash")
    print("=" * 70)
    print()

    # Long/Cash (current)
    eq_lc, trades_lc = strategy_trend(df, long_only=False)
    returns_lc = eq_lc.pct_change().dropna()
    total_lc = (eq_lc.iloc[-1] / eq_lc.iloc[0] - 1) if len(eq_lc) > 0 else 0
    vol_lc = returns_lc.std() * np.sqrt(365 * 24 / 4)
    sharpe_lc = (total_lc / (len(returns_lc) / (365 * 24 / 4))) / vol_lc if vol_lc > 0 else 0

    # Long-only
    eq_lo, trades_lo = strategy_trend(df, long_only=True)
    returns_lo = eq_lo.pct_change().dropna()
    total_lo = (eq_lo.iloc[-1] / eq_lo.iloc[0] - 1) if len(eq_lo) > 0 else 0
    vol_lo = returns_lo.std() * np.sqrt(365 * 24 / 4)
    sharpe_lo = (total_lo / (len(returns_lo) / (365 * 24 / 4))) / vol_lo if vol_lo > 0 else 0

    print(f"{'Mode':<15} {'Return':>8} {'Trades':>8} {'Sharpe':>8}")
    print("-" * 40)
    print(f"{'Long/Cash':<15} {total_lc*100:>7.2f}% {len(trades_lc):>8} {sharpe_lc:>8.2f}")
    print(f"{'Long-only':<15} {total_lo*100:>7.2f}% {len(trades_lo):>8} {sharpe_lo:>8.2f}")

    print()
    print("=" * 70)
    print("  Sprint 7 Complete")
    print("=" * 70)


if __name__ == '__main__':
    main()
