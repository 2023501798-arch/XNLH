"""
Sprint 9: Final Structure Audit

1. Top winning trade analysis
2. Long vs Short attribution
3. Short stress test
4. Cross asset parameter stability
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


def load_data(symbol, timeframe, start='2020-01-01'):
    try:
        df = load(symbol, timeframe)
        return df[df.index >= start].copy()
    except:
        return None


def strategy_trend(df, fast=20, slow=100):
    """趋势策略 - 详细记录每笔交易"""
    ma_fast = df['close'].rolling(fast).mean()
    ma_slow = df['close'].rolling(slow).mean()
    daily_ma = df['close'].rolling(200).mean()

    equity = 10000
    position = 0
    entry_price = 0
    trades = []

    for i in range(max(slow, 200), len(df)):
        price = df['close'].iloc[i]

        # 退出
        if position != 0:
            pnl = (price - entry_price) / entry_price * position

            if (position == 1 and price < ma_slow.iloc[i]) or \
               (position == -1 and price > ma_slow.iloc[i]):
                equity *= (1 + pnl * 0.5 * 4)
                equity *= 0.9993
                trades.append({
                    'pnl': pnl,
                    'direction': 'long' if position == 1 else 'short',
                    'entry_idx': entry_idx,
                    'exit_idx': i,
                    'entry_price': entry_price,
                    'exit_price': price,
                    'entry_time': df.index[entry_idx],
                    'exit_time': df.index[i],
                })
                position = 0

        # 入场
        if position == 0:
            ma_val = ma_slow.iloc[i]
            ma_prev = ma_slow.iloc[i - 10]
            slope = (ma_val - ma_prev) / ma_prev if ma_prev > 0 else 0
            if slope <= 0:
                continue

            if (ma_fast.iloc[i] > ma_slow.iloc[i] and
                ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
                price > daily_ma.iloc[i]):
                entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                entry_idx = i
                position = 1
                equity *= 0.9993

            elif (ma_fast.iloc[i] < ma_slow.iloc[i] and
                  ma_fast.iloc[i-1] >= ma_slow.iloc[i-1] and
                  price < daily_ma.iloc[i]):
                entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                entry_idx = i
                position = -1
                equity *= 0.9993

    return equity, trades


def analyze_top_trades(df, trades, n=10):
    """分析 Top N 交易"""
    # 计算每笔收益
    for t in trades:
        t['actual_pnl'] = t['pnl'] * 0.5 * 4  # 50% pos, 4x leverage

    # 排序
    sorted_trades = sorted(trades, key=lambda x: x['actual_pnl'], reverse=True)

    print(f"Top {n} Trades:")
    print(f"{'#':>3} {'Dir':>6} {'Entry':>12} {'Exit':>12} {'Days':>6} {'PnL':>8} {'Capture':>10}")
    print("-" * 65)

    for i, t in enumerate(sorted_trades[:n]):
        entry_idx = t['entry_idx']
        exit_idx = t['exit_idx']
        entry_price = t['entry_price']
        exit_price = t['exit_price']

        # 持仓天数
        hold_bars = exit_idx - entry_idx
        hold_days = hold_bars * 4 / 24  # 4H bars to days

        # 市场变动
        market_move = (exit_price - entry_price) / entry_price * 100
        if t['direction'] == 'short':
            market_move = -market_move

        # 捕获率
        capture = t['actual_pnl'] * 100 / market_move if market_move != 0 else 0

        print(f"{i+1:>3} {t['direction']:>6} {t['entry_time'].strftime('%Y-%m-%d'):>12} {t['exit_time'].strftime('%Y-%m-%d'):>12} {hold_days:>5.1f}d {t['actual_pnl']*100:>7.2f}% {capture:>9.1f}%")


def long_short_attribution(trades):
    """Long vs Short 归因"""
    long_trades = [t for t in trades if t['direction'] == 'long']
    short_trades = [t for t in trades if t['direction'] == 'short']

    long_pnl = sum(t['pnl'] * 0.5 * 4 for t in long_trades) * 100
    short_pnl = sum(t['pnl'] * 0.5 * 4 for t in short_trades) * 100

    # 最大单笔亏损
    all_pnls = [t['pnl'] * 0.5 * 4 for t in trades]
    largest_loss = min(all_pnls) * 100 if all_pnls else 0

    # Long 最大回撤
    long_equity = 10000
    long_peak = long_equity
    long_dd = 0
    for t in long_trades:
        pnl = t['pnl'] * 0.5 * 4
        long_equity *= (1 + pnl)
        if long_equity > long_peak:
            long_peak = long_equity
        dd = (long_peak - long_equity) / long_peak
        if dd > long_dd:
            long_dd = dd

    # Short 最大回撤
    short_equity = 10000
    short_peak = short_equity
    short_dd = 0
    for t in short_trades:
        pnl = t['pnl'] * 0.5 * 4
        short_equity *= (1 + pnl)
        if short_equity > short_peak:
            short_peak = short_equity
        dd = (short_peak - short_equity) / short_peak
        if dd > short_dd:
            short_dd = dd

    return {
        'long_trades': len(long_trades),
        'short_trades': len(short_trades),
        'long_pnl': long_pnl,
        'short_pnl': short_pnl,
        'long_dd': long_dd * 100,
        'short_dd': short_dd * 100,
        'largest_loss': largest_loss,
    }


def main():
    print("=" * 70)
    print("  Sprint 9: Final Structure Audit")
    print("=" * 70)
    print()

    df = load_data('BTC-USDT-SWAP', '4H', '2020-01-01')
    eq, trades = strategy_trend(df)
    print(f"BTC: {len(trades)} trades | Return: {(eq/10000-1)*100:.2f}%")
    print()

    # ── 1. Top winning trade analysis ──
    print("=" * 70)
    print("  1. Top Winning Trade Analysis")
    print("=" * 70)
    print()
    analyze_top_trades(df, trades, n=10)

    # ── 2. Long vs Short attribution ──
    print()
    print("=" * 70)
    print("  2. Long vs Short Attribution")
    print("=" * 70)
    print()

    attr = long_short_attribution(trades)
    print(f"Long trades:  {attr['long_trades']} | PnL: {attr['long_pnl']:.2f}% | Max DD: {attr['long_dd']:.1f}%")
    print(f"Short trades: {attr['short_trades']} | PnL: {attr['short_pnl']:.2f}% | Max DD: {attr['short_dd']:.1f}%")
    print(f"Largest single loss: {attr['largest_loss']:.2f}%")

    # ── 3. Short stress test ──
    print()
    print("=" * 70)
    print("  3. Short Stress Test")
    print("=" * 70)
    print()

    # 2021 bull market
    df_2021 = load_data('BTC-USDT-SWAP', '4H', '2021-01-01')
    df_2021 = df_2021[df_2021.index < '2022-01-01']
    eq_2021, trades_2021 = strategy_trend(df_2021)
    short_2021 = [t for t in trades_2021 if t['direction'] == 'short']
    short_pnl_2021 = sum(t['pnl'] * 0.5 * 4 for t in short_2021) * 100

    print(f"2021 Bull Market:")
    print(f"  Short trades: {len(short_2021)}")
    print(f"  Short PnL: {short_pnl_2021:.2f}%")

    # 2022 bear market
    df_2022 = load_data('BTC-USDT-SWAP', '4H', '2022-01-01')
    df_2022 = df_2022[df_2022.index < '2023-01-01']
    eq_2022, trades_2022 = strategy_trend(df_2022)
    short_2022 = [t for t in trades_2022 if t['direction'] == 'short']
    short_pnl_2022 = sum(t['pnl'] * 0.5 * 4 for t in short_2022) * 100

    print(f"2022 Bear Market:")
    print(f"  Short trades: {len(short_2022)}")
    print(f"  Short PnL: {short_pnl_2022:.2f}%")

    # ── 4. Cross asset parameter stability ──
    print()
    print("=" * 70)
    print("  4. Cross Asset Parameter Stability")
    print("=" * 70)
    print()

    assets = [
        ('BTC', 'BTC-USDT-SWAP', '4H'),
        ('ETH', 'ETH-USDT-SWAP', '4H'),
        ('QQQ', 'QQQ-USDT-SWAP', '1D'),
        ('SPY', 'SPY-USDT-SWAP', '1D'),
    ]

    print(f"{'Asset':<8} {'Fast':>6} {'Slow':>6} {'Return':>10} {'Trades':>8}")
    print("-" * 40)

    for name, symbol, tf in assets:
        df_asset = load_data(symbol, tf, '2020-01-01')
        if df_asset is None or len(df_asset) < 200:
            print(f"{name:<8} {'N/A':>6} {'N/A':>6} {'No data':>10} {'N/A':>8}")
            continue

        # 测试不同参数组合
        for fast, slow in [(10, 50), (20, 100), (50, 200)]:
            if tf == '1D':
                eq, trades = strategy_trend(df_asset, fast=fast, slow=slow)
            else:
                eq, trades = strategy_trend(df_asset, fast=fast, slow=slow)
            ret = (eq / 10000 - 1) * 100
            print(f"{name if fast == 10 else '':<8} {fast:>6} {slow:>6} {ret:>9.2f}% {len(trades):>8}")

    print()
    print("=" * 70)
    print("  Sprint 9 Complete")
    print("=" * 70)


if __name__ == '__main__':
    main()
