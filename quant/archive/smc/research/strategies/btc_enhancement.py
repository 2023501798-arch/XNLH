"""
BTC 趋势策略增强实验

保持：MA(20,100) + ATR 3x 止损
测试：
1. 多周期确认（4H + Daily）
2. 波动率过滤
3. 仓位管理
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


INITIAL_CAPITAL = 10000
TOTAL_COST = 0.0007  # 0.07%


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
        'sharpe': sharpe,
        'max_drawdown': max_dd,
        'trades': trades_count,
    }


def load_data():
    """加载数据"""
    df = load('BTC-USDT-SWAP', '4H')
    return df[df.index >= '2020-01-01'].copy()


def calc_atr(df, period=14):
    """计算 ATR"""
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(period).mean()


# ── 基线：Dual MA + ATR Stop ──
def strategy_baseline(df, fast=20, slow=100, atr_mult=3.0):
    ma_fast = df['close'].rolling(fast).mean()
    ma_slow = df['close'].rolling(slow).mean()
    atr = calc_atr(df)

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

            if price <= stop_loss:
                equity = equity * (1 + pnl) * (1 - TOTAL_COST)
                position = 0
                trades += 1
            elif ma_fast.iloc[i] < ma_slow.iloc[i] and ma_fast.iloc[i-1] >= ma_slow.iloc[i-1]:
                equity = equity * (1 + pnl) * (1 - TOTAL_COST)
                position = 0
                trades += 1
            else:
                new_stop = price - atr.iloc[i] * atr_mult
                if new_stop > stop_loss:
                    stop_loss = new_stop
        else:
            equity_curve[df.index[i]] = equity

            if ma_fast.iloc[i] > ma_slow.iloc[i] and ma_fast.iloc[i-1] <= ma_slow.iloc[i-1]:
                position = 1
                entry_price = price
                stop_loss = price - atr.iloc[i] * atr_mult
                equity = equity * (1 - TOTAL_COST)
                trades += 1

    return equity_curve, trades


# ── 实验 5：多周期确认 ──
def strategy_multi_tf(df, fast=20, slow=100, atr_mult=3.0):
    """4H + Daily 趋势确认"""
    ma_fast = df['close'].rolling(fast).mean()
    ma_slow = df['close'].rolling(slow).mean()
    atr = calc_atr(df)

    # Daily MA (200 bar = 200 days on daily, but we use 4H so 200*6=1200)
    daily_ma = df['close'].rolling(1200).mean()

    equity = INITIAL_CAPITAL
    equity_curve = pd.Series(dtype=float)
    position = 0
    entry_price = 0
    stop_loss = 0
    trades = 0

    for i in range(max(slow, 1200), len(df)):
        price = df['close'].iloc[i]

        if position > 0:
            pnl = (price - entry_price) / entry_price
            equity_curve[df.index[i]] = equity * (1 + pnl)

            if price <= stop_loss:
                equity = equity * (1 + pnl) * (1 - TOTAL_COST)
                position = 0
                trades += 1
            elif ma_fast.iloc[i] < ma_slow.iloc[i] and ma_fast.iloc[i-1] >= ma_slow.iloc[i-1]:
                equity = equity * (1 + pnl) * (1 - TOTAL_COST)
                position = 0
                trades += 1
            else:
                new_stop = price - atr.iloc[i] * atr_mult
                if new_stop > stop_loss:
                    stop_loss = new_stop
        else:
            equity_curve[df.index[i]] = equity

            # 开仓条件：4H 金叉 + 价格在日线 MA 上方
            if (ma_fast.iloc[i] > ma_slow.iloc[i] and
                ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
                price > daily_ma.iloc[i]):
                position = 1
                entry_price = price
                stop_loss = price - atr.iloc[i] * atr_mult
                equity = equity * (1 - TOTAL_COST)
                trades += 1

    return equity_curve, trades


# ── 实验 6：波动率过滤 ──
def strategy_vol_filter(df, fast=20, slow=100, atr_mult=3.0, vol_period=20):
    """趋势 + 波动率过滤"""
    ma_fast = df['close'].rolling(fast).mean()
    ma_slow = df['close'].rolling(slow).mean()
    atr = calc_atr(df)

    # 波动率
    returns = df['close'].pct_change()
    vol = returns.rolling(vol_period).std() * np.sqrt(365 * 24 / 4)
    vol_percentile = vol.rolling(200).rank(pct=True)

    equity = INITIAL_CAPITAL
    equity_curve = pd.Series(dtype=float)
    position = 0
    entry_price = 0
    stop_loss = 0
    trades = 0

    for i in range(max(slow, 200), len(df)):
        price = df['close'].iloc[i]

        if position > 0:
            pnl = (price - entry_price) / entry_price
            equity_curve[df.index[i]] = equity * (1 + pnl)

            if price <= stop_loss:
                equity = equity * (1 + pnl) * (1 - TOTAL_COST)
                position = 0
                trades += 1
            elif ma_fast.iloc[i] < ma_slow.iloc[i] and ma_fast.iloc[i-1] >= ma_slow.iloc[i-1]:
                equity = equity * (1 + pnl) * (1 - TOTAL_COST)
                position = 0
                trades += 1
            else:
                new_stop = price - atr.iloc[i] * atr_mult
                if new_stop > stop_loss:
                    stop_loss = new_stop
        else:
            equity_curve[df.index[i]] = equity

            # 开仓条件：金叉 + 波动率不在极端高位
            if (ma_fast.iloc[i] > ma_slow.iloc[i] and
                ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
                vol_percentile.iloc[i] < 0.8):  # 波动率不在顶部 20%
                position = 1
                entry_price = price
                stop_loss = price - atr.iloc[i] * atr_mult
                equity = equity * (1 - TOTAL_COST)
                trades += 1

    return equity_curve, trades


# ── 实验 7：仓位管理 ──
def strategy_position_sizing(df, fast=20, slow=100, atr_mult=3.0, target_vol=0.15):
    """趋势 + 波动率仓位管理"""
    ma_fast = df['close'].rolling(fast).mean()
    ma_slow = df['close'].rolling(slow).mean()
    atr = calc_atr(df)

    # 波动率
    returns = df['close'].pct_change()
    vol = returns.rolling(20).std() * np.sqrt(365 * 24 / 4)

    equity = INITIAL_CAPITAL
    equity_curve = pd.Series(dtype=float)
    position = 0
    entry_price = 0
    stop_loss = 0
    trades = 0
    current_size = 1.0

    for i in range(slow, len(df)):
        price = df['close'].iloc[i]

        if position > 0:
            pnl = (price - entry_price) / entry_price
            equity_curve[df.index[i]] = equity * (1 + pnl * current_size)

            if price <= stop_loss:
                equity = equity * (1 + pnl * current_size) * (1 - TOTAL_COST)
                position = 0
                trades += 1
            elif ma_fast.iloc[i] < ma_slow.iloc[i] and ma_fast.iloc[i-1] >= ma_slow.iloc[i-1]:
                equity = equity * (1 + pnl * current_size) * (1 - TOTAL_COST)
                position = 0
                trades += 1
            else:
                new_stop = price - atr.iloc[i] * atr_mult
                if new_stop > stop_loss:
                    stop_loss = new_stop
        else:
            equity_curve[df.index[i]] = equity

            if ma_fast.iloc[i] > ma_slow.iloc[i] and ma_fast.iloc[i-1] <= ma_slow.iloc[i-1]:
                position = 1
                entry_price = price
                stop_loss = price - atr.iloc[i] * atr_mult

                # 根据波动率调整仓位
                current_vol = vol.iloc[i] if vol.iloc[i] > 0 else 0.5
                current_size = min(target_vol / current_vol, 1.0)
                current_size = max(current_size, 0.2)  # 最小 20%

                equity = equity * (1 - TOTAL_COST)
                trades += 1

    return equity_curve, trades


def main():
    print("=" * 70)
    print("  BTC 趋势策略增强实验")
    print("=" * 70)
    print()

    df = load_data()
    print(f"数据: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}")
    print()

    # ── 基线 ──
    print("Running: Baseline (MA20/100 + ATR 3x)...")
    eq, trades = strategy_baseline(df)
    metrics = calc_metrics(eq, trades)
    print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}% | Trades: {metrics['trades']}")

    # ── 实验 5：多周期确认 ──
    print()
    print("Running: Multi-TF (4H + Daily filter)...")
    eq, trades = strategy_multi_tf(df)
    metrics = calc_metrics(eq, trades)
    print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}% | Trades: {metrics['trades']}")

    # ── 实验 6：波动率过滤 ──
    print()
    print("Running: Vol Filter (vol < 80th percentile)...")
    eq, trades = strategy_vol_filter(df)
    metrics = calc_metrics(eq, trades)
    print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}% | Trades: {metrics['trades']}")

    # ── 实验 7：仓位管理 ──
    print()
    print("Running: Position Sizing (target vol 15%)...")
    eq, trades = strategy_position_sizing(df)
    metrics = calc_metrics(eq, trades)
    print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}% | Trades: {metrics['trades']}")

    print()
    print("=" * 70)
    print("  实验完成")
    print("=" * 70)


if __name__ == '__main__':
    main()
