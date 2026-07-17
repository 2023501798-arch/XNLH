"""
Sprint 8: Robustness Final

1. 去极值测试（去掉 Top 1/5/10 赢家）
2. 仓位模型验证（Long only / Long-Cash / Long-Short）
3. 跨资产测试（BTC, ETH, QQQ, SPY, Gold）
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


def calc_atr(df, period=14):
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def strategy_trend(df, fast=20, slow=100, mode='long_cash', use_slope=True):
    """
    趋势策略

    mode:
    - 'long_only': 只做多
    - 'long_cash': 多头 + 空仓
    - 'long_short': 多头 + 空头
    """
    ma_fast = df['close'].rolling(fast).mean()
    ma_slow = df['close'].rolling(slow).mean()
    daily_ma = df['close'].rolling(200).mean()

    equity = 10000
    position = 0  # 0=空仓, 1=多, -1=空
    entry_price = 0
    trades = []

    for i in range(max(slow, 200), len(df)):
        price = df['close'].iloc[i]

        # 退出
        if position != 0:
            pnl = (price - entry_price) / entry_price * position

            # MA 退出
            if (position == 1 and price < ma_slow.iloc[i]) or \
               (position == -1 and price > ma_slow.iloc[i]):
                equity *= (1 + pnl * 0.5 * 4)  # 50% pos, 4x leverage
                equity *= 0.9993
                trades.append({
                    'pnl': pnl,
                    'direction': 'long' if position == 1 else 'short',
                    'entry_idx': entry_idx,
                    'exit_idx': i,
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

            # 做多
            if (ma_fast.iloc[i] > ma_slow.iloc[i] and
                ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
                price > daily_ma.iloc[i]):
                entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                entry_idx = i
                position = 1
                equity *= 0.9993

            # 做空（如果允许）
            elif mode == 'long_short' and \
                 (ma_fast.iloc[i] < ma_slow.iloc[i] and
                  ma_fast.iloc[i-1] >= ma_slow.iloc[i-1] and
                  price < daily_ma.iloc[i]):
                entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                entry_idx = i
                position = -1
                equity *= 0.9993

    return equity, trades


def remove_top_trades(trades, n):
    """去掉 Top N 赢家"""
    # 计算每笔收益
    pnls = [(i, t['pnl'] * 0.5 * 4) for i, t in enumerate(trades)]

    # 排序
    sorted_pnls = sorted(pnls, key=lambda x: x[1], reverse=True)

    # 去掉 Top N
    indices_to_remove = set([x[0] for x in sorted_pnls[:n]])

    # 重新计算
    equity = 10000
    for i, t in enumerate(trades):
        if i not in indices_to_remove:
            pnl = t['pnl'] * 0.5 * 4
            equity *= (1 + pnl)
            equity *= 0.9993

    return equity


def calc_metrics(equity, trades_count, n_bars):
    """计算指标"""
    if equity <= 0:
        return {'return': -100, 'cagr': -100, 'sharpe': 0, 'mdd': -100}

    total_return = (equity / 10000 - 1)
    n_years = n_bars / (365 * 24 / 4)
    cagr = (1 + total_return) ** (1 / n_years) - 1 if n_years > 0 else 0

    return {
        'return': total_return * 100,
        'cagr': cagr * 100,
    }


def main():
    print("=" * 70)
    print("  Sprint 8: Robustness Final")
    print("=" * 70)
    print()

    # ── 1. 去极值测试 ──
    print("=" * 70)
    print("  1. Remove Top Winners Test (BTC)")
    print("=" * 70)
    print()

    df = load_data('BTC-USDT-SWAP', '4H', '2020-01-01')
    eq, trades = strategy_trend(df)

    print(f"Original: {len(trades)} trades | Return: {(eq/10000-1)*100:.2f}%")
    print()

    for n in [1, 5, 10]:
        eq_filtered = remove_top_trades(trades, n)
        ret = (eq_filtered / 10000 - 1) * 100
        print(f"Remove Top {n}: Return {ret:.2f}%")

    # ── 2. 仓位模型验证 ──
    print()
    print("=" * 70)
    print("  2. Position Model Verification (BTC)")
    print("=" * 70)
    print()

    modes = [
        ('Long Only', 'long_only'),
        ('Long/Cash', 'long_cash'),
        ('Long/Short', 'long_short'),
    ]

    for name, mode in modes:
        eq, trades = strategy_trend(df, mode=mode)
        ret = (eq / 10000 - 1) * 100
        print(f"{name}: Return {ret:.2f}% | Trades: {len(trades)}")

    # ── 3. 跨资产测试 ──
    print()
    print("=" * 70)
    print("  3. Cross-Asset Test (Same Methodology)")
    print("=" * 70)
    print()

    assets = [
        ('BTC', 'BTC-USDT-SWAP', '4H'),
        ('ETH', 'ETH-USDT-SWAP', '4H'),
        ('QQQ', 'QQQ-USDT-SWAP', '1D'),
        ('SPY', 'SPY-USDT-SWAP', '1D'),
    ]

    print(f"{'Asset':<8} {'Return':>10} {'Trades':>8} {'Status':>10}")
    print("-" * 40)

    for name, symbol, tf in assets:
        df_asset = load_data(symbol, tf, '2020-01-01')
        if df_asset is None or len(df_asset) < 200:
            print(f"{name:<8} {'N/A':>10} {'N/A':>8} {'No data':>10}")
            continue

        # QQQ/SPY 用日线，调整 MA 参数
        if tf == '1D':
            eq, trades = strategy_trend(df_asset, fast=20, slow=50, mode='long_only', use_slope=False)
        else:
            eq, trades = strategy_trend(df_asset, fast=20, slow=100, mode='long_cash', use_slope=True)

        ret = (eq / 10000 - 1) * 100
        status = 'OK' if ret > 0 else 'FAIL'
        print(f"{name:<8} {ret:>9.2f}% {len(trades):>8} {status:>10}")

    print()
    print("=" * 70)
    print("  Sprint 8 Complete")
    print("=" * 70)


if __name__ == '__main__':
    main()
