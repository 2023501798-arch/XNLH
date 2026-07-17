"""
BTC 趋势策略稳健性测试

测试：
1. MA 参数矩阵
2. 市场分段
3. 手续费压力
4. ATR 止损变体
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


# ── 基础配置 ──────────────────────────────────────
INITIAL_CAPITAL = 10000
FEE_RATE = 0.0005
SLIPPAGE = 0.0002
TOTAL_COST = FEE_RATE + SLIPPAGE


def load_data():
    """加载数据"""
    df = load('BTC-USDT-SWAP', '4H')
    return df[df.index >= '2020-01-01'].copy()


def calc_metrics(equity_series, trades_count=0):
    """计算指标"""
    returns = equity_series.pct_change().dropna()
    if len(returns) == 0 or equity_series.iloc[-1] == 0:
        return {}

    total_return = (equity_series.iloc[-1] / equity_series.iloc[0] - 1)
    n_years = len(returns) / (365 * 24 / 4)
    cagr = (1 + total_return) ** (1 / n_years) - 1 if n_years > 0 else 0
    vol = returns.std() * np.sqrt(365 * 24 / 4)
    sharpe = cagr / vol if vol > 0 else 0
    peak = equity_series.cummax()
    drawdown = (equity_series - peak) / peak
    max_dd = drawdown.min()

    return {
        'total_return': total_return,
        'cagr': cagr,
        'volatility': vol,
        'sharpe': sharpe,
        'max_drawdown': max_dd,
        'trades': trades_count,
    }


def strategy_dual_ma(df, fast=50, slow=200, cost=TOTAL_COST):
    """双均线策略"""
    ma_fast = df['close'].rolling(fast).mean()
    ma_slow = df['close'].rolling(slow).mean()

    equity = INITIAL_CAPITAL
    equity_curve = pd.Series(dtype=float)
    position = 0
    entry_price = 0
    trades = 0

    for i in range(slow, len(df)):
        price = df['close'].iloc[i]

        if position > 0:
            pnl = (price - entry_price) / entry_price
            equity_curve[df.index[i]] = equity * (1 + pnl)

            if ma_fast.iloc[i] < ma_slow.iloc[i] and ma_fast.iloc[i-1] >= ma_slow.iloc[i-1]:
                equity = equity * (1 + pnl) * (1 - cost)
                position = 0
                trades += 1
        else:
            equity_curve[df.index[i]] = equity

            if ma_fast.iloc[i] > ma_slow.iloc[i] and ma_fast.iloc[i-1] <= ma_slow.iloc[i-1]:
                position = 1
                entry_price = price
                equity = equity * (1 - cost)
                trades += 1

    return equity_curve, trades


def strategy_dual_ma_atr(df, fast=20, slow=100, atr_period=14, atr_mult=2.0, cost=TOTAL_COST):
    """双均线 + ATR 止损"""
    ma_fast = df['close'].rolling(fast).mean()
    ma_slow = df['close'].rolling(slow).mean()

    # ATR
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    atr = tr.rolling(atr_period).mean()

    equity = INITIAL_CAPITAL
    equity_curve = pd.Series(dtype=float)
    position = 0
    entry_price = 0
    stop_loss = 0
    trades = 0

    for i in range(slow, len(df)):
        price = df['close'].iloc[i]

        if position > 0:
            pnl = (price - entry_price) / entry_price
            equity_curve[df.index[i]] = equity * (1 + pnl)

            # ATR 止损
            if price <= stop_loss:
                equity = equity * (1 + pnl) * (1 - cost)
                position = 0
                trades += 1
            # 均线死叉
            elif ma_fast.iloc[i] < ma_slow.iloc[i] and ma_fast.iloc[i-1] >= ma_slow.iloc[i-1]:
                equity = equity * (1 + pnl) * (1 - cost)
                position = 0
                trades += 1
            else:
                # 更新止损（跟踪）
                new_stop = price - atr.iloc[i] * atr_mult
                if new_stop > stop_loss:
                    stop_loss = new_stop
        else:
            equity_curve[df.index[i]] = equity

            # 均线金叉开仓
            if ma_fast.iloc[i] > ma_slow.iloc[i] and ma_fast.iloc[i-1] <= ma_slow.iloc[i-1]:
                position = 1
                entry_price = price
                stop_loss = price - atr.iloc[i] * atr_mult
                equity = equity * (1 - cost)
                trades += 1

    return equity_curve, trades


def main():
    print("=" * 70)
    print("  BTC 趋势策略稳健性测试")
    print("=" * 70)
    print()

    df = load_data()
    print(f"数据: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}")
    print()

    # ── 实验 1: 参数矩阵 ──
    print("=" * 70)
    print("  实验 1: 参数矩阵")
    print("=" * 70)
    print()

    fast_params = [10, 20, 30, 40, 50]
    slow_params = [80, 100, 150, 200, 300]

    print(f"{'':>8}", end='')
    for s in slow_params:
        print(f"  Slow={s:>3}", end='')
    print()
    print("-" * 60)

    for f in fast_params:
        print(f"Fast={f:>2}", end='')
        for s in slow_params:
            if f >= s:
                print(f"{'N/A':>10}", end='')
                continue
            eq, trades = strategy_dual_ma(df, fast=f, slow=s)
            metrics = calc_metrics(eq, trades)
            sharpe = metrics.get('sharpe', 0)
            print(f"  {sharpe:>8.2f}", end='')
        print()

    print()
    print("Sharpe > 1.0 的组合是稳定区域")
    print()

    # ── 实验 2: 市场分段 ──
    print("=" * 70)
    print("  实验 2: 市场分段")
    print("=" * 70)
    print()

    periods = [
        ('Bull 2020-2021', '2020-01-01', '2021-12-31'),
        ('Bear 2022', '2022-01-01', '2022-12-31'),
        ('Recovery 2023-2026', '2023-01-01', '2026-12-31'),
    ]

    for name, start, end in periods:
        df_period = df[(df.index >= start) & (df.index < end)]
        if len(df_period) < 200:
            print(f"{name}: 数据不足")
            continue

        eq, trades = strategy_dual_ma(df_period, fast=20, slow=100)
        metrics = calc_metrics(eq, trades)

        print(f"{name}:")
        print(f"  Return: {metrics['total_return']*100:.2f}%")
        print(f"  Sharpe: {metrics['sharpe']:.2f}")
        print(f"  MDD: {metrics['max_drawdown']*100:.1f}%")
        print(f"  Trades: {metrics['trades']}")
        print()

    # ── 实验 3: 手续费压力 ──
    print("=" * 70)
    print("  实验 3: 手续费压力测试")
    print("=" * 70)
    print()

    fee_tests = [
        ('Base (0.05%+0.02%)', 0.0005, 0.0002),
        ('Medium (0.1%+0.05%)', 0.001, 0.0005),
        ('High (0.2%+0.1%)', 0.002, 0.001),
    ]

    for name, fee, slip in fee_tests:
        cost = fee + slip
        eq, trades = strategy_dual_ma(df, fast=20, slow=100, cost=cost)
        metrics = calc_metrics(eq, trades)

        print(f"{name}:")
        print(f"  Return: {metrics['total_return']*100:.2f}%")
        print(f"  Sharpe: {metrics['sharpe']:.2f}")
        print(f"  Trades: {metrics['trades']}")
        print()

    # ── 实验 4: ATR 止损变体 ──
    print("=" * 70)
    print("  实验 4: ATR 止损变体")
    print("=" * 70)
    print()

    atr_tests = [
        ('No ATR stop', None),
        ('ATR 1.5x', 1.5),
        ('ATR 2.0x', 2.0),
        ('ATR 3.0x', 3.0),
    ]

    for name, atr_mult in atr_tests:
        if atr_mult is None:
            eq, trades = strategy_dual_ma(df, fast=20, slow=100)
        else:
            eq, trades = strategy_dual_ma_atr(df, fast=20, slow=100, atr_mult=atr_mult)
        metrics = calc_metrics(eq, trades)

        print(f"{name}:")
        print(f"  Return: {metrics['total_return']*100:.2f}%")
        print(f"  Sharpe: {metrics['sharpe']:.2f}")
        print(f"  MDD: {metrics['max_drawdown']*100:.1f}%")
        print(f"  Trades: {metrics['trades']}")
        print()

    print("=" * 70)
    print("  测试完成")
    print("=" * 70)


if __name__ == '__main__':
    main()
