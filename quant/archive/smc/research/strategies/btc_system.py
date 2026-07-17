"""
BTC Trend System v2

固定：MA20/100 + Daily确认 + ATR 3x
测试：
1. 仓位模型 A/B/C
2. 交易归因
3. Walk-forward OOS
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


INITIAL_CAPITAL = 10000
TOTAL_COST = 0.0007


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


def calc_atr(df, period=14):
    """计算 ATR"""
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def load_data():
    """加载数据"""
    df = load('BTC-USDT-SWAP', '4H')
    return df[df.index >= '2020-01-01'].copy()


# ── 策略核心：MA + Daily + ATR ──
def strategy_core(df, fast=20, slow=100, atr_mult=3.0, position_func=None):
    """
    核心策略

    Args:
        position_func: 仓位函数，接收 (df, i, ma_fast, ma_slow, atr) 返回仓位比例
    """
    ma_fast = df['close'].rolling(fast).mean()
    ma_slow = df['close'].rolling(slow).mean()
    atr = calc_atr(df)

    # Daily MA (200 bar on 4H = ~33 days)
    daily_ma = df['close'].rolling(200).mean()

    equity = INITIAL_CAPITAL
    equity_curve = pd.Series(dtype=float)
    position = 0
    entry_price = 0
    stop_loss = 0
    trades = []
    current_size = 1.0

    for i in range(max(slow, 200), len(df)):
        price = df['close'].iloc[i]

        if position > 0:
            pnl = (price - entry_price) / entry_price
            equity_curve[df.index[i]] = equity * (1 + pnl * current_size)

            # 止损
            if price <= stop_loss:
                equity = equity * (1 + pnl * current_size) * (1 - TOTAL_COST)
                trades.append({'exit_idx': i, 'pnl': pnl, 'reason': 'SL'})
                position = 0
            # 均线死叉
            elif ma_fast.iloc[i] < ma_slow.iloc[i] and ma_fast.iloc[i-1] >= ma_slow.iloc[i-1]:
                equity = equity * (1 + pnl * current_size) * (1 - TOTAL_COST)
                trades.append({'exit_idx': i, 'pnl': pnl, 'reason': 'MA cross'})
                position = 0
            else:
                # 更新止损
                new_stop = price - atr.iloc[i] * atr_mult
                if new_stop > stop_loss:
                    stop_loss = new_stop
        else:
            equity_curve[df.index[i]] = equity

            # 开仓条件：4H 金叉 + 价格在 Daily MA 上方
            if (ma_fast.iloc[i] > ma_slow.iloc[i] and
                ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
                price > daily_ma.iloc[i]):

                # 计算仓位
                if position_func:
                    current_size = position_func(df, i, ma_fast, ma_slow, atr)
                else:
                    current_size = 1.0

                position = 1
                entry_price = price
                stop_loss = price - atr.iloc[i] * atr_mult
                equity = equity * (1 - TOTAL_COST)
                trades.append({'entry_idx': i, 'entry_price': price, 'size': current_size})

    return equity_curve, trades


# ── 仓位模型 A：固定 100% ──
def position_fixed(df, i, ma_fast, ma_slow, atr):
    return 1.0


# ── 仓位模型 B：趋势强度分级 ──
def position_trend_strength(df, i, ma_fast, ma_slow, atr):
    """根据 MA 距离判断趋势强度"""
    price = df['close'].iloc[i]
    ma = ma_slow.iloc[i]

    if ma <= 0:
        return 0.5

    distance = (price - ma) / ma

    if distance > 0.1:    # 强趋势
        return 1.0
    elif distance > 0.05: # 普通趋势
        return 0.5
    else:                 # 弱趋势
        return 0.25


# ── 仓位模型 C：波动率调整 ──
def position_vol_adjusted(df, i, ma_fast, ma_slow, atr):
    """根据波动率调整仓位"""
    price = df['close'].iloc[i]

    if atr.iloc[i] <= 0 or price <= 0:
        return 0.5

    # ATR 百分比
    atr_pct = atr.iloc[i] / price

    # 波动率越高，仓位越小
    if atr_pct < 0.02:    # 低波动
        return 1.0
    elif atr_pct < 0.04:  # 中等波动
        return 0.5
    else:                 # 高波动
        return 0.25


# ── 交易归因 ──
def trade_attribution(df, trades):
    """交易归因分析"""
    results = []

    for t in trades:
        if 'entry_idx' in t and 'exit_idx' in t:
            entry_idx = t['entry_idx']
            exit_idx = t['exit_idx']

            if entry_idx < len(df) and exit_idx < len(df):
                entry_time = df.index[entry_idx]
                exit_time = df.index[exit_idx]
                entry_price = df.iloc[entry_idx]['close']
                exit_price = df.iloc[exit_idx]['close']

                results.append({
                    'entry_time': entry_time,
                    'exit_time': exit_time,
                    'entry_price': entry_price,
                    'exit_price': exit_price,
                    'pnl': t.get('pnl', 0),
                    'reason': t.get('reason', ''),
                    'size': t.get('size', 1.0),
                })

    return results


def main():
    print("=" * 70)
    print("  BTC Trend System v2")
    print("=" * 70)
    print()

    df = load_data()
    print(f"数据: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}")
    print()

    # ── 仓位模型测试 ──
    print("=" * 70)
    print("  仓位模型测试")
    print("=" * 70)
    print()

    models = [
        ('A: 固定 100%', position_fixed),
        ('B: 趋势强度', position_trend_strength),
        ('C: 波动率调整', position_vol_adjusted),
    ]

    results = []
    for name, pos_func in models:
        print(f"Running: {name}...")
        eq, trades = strategy_core(df, position_func=pos_func)
        metrics = calc_metrics(eq, len(trades))
        metrics['name'] = name
        results.append(metrics)
        print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}% | Trades: {metrics['trades']}")

    print()
    print("对比:")
    print(f"{'Model':<20} {'Return':>8} {'Sharpe':>8} {'MDD':>8} {'Trades':>8}")
    print("-" * 55)
    for r in results:
        print(f"{r['name']:<20} {r['total_return']*100:>7.2f}% {r['sharpe']:>8.2f} {r['max_drawdown']*100:>7.1f}% {r['trades']:>8}")

    # ── 交易归因 ──
    print()
    print("=" * 70)
    print("  交易归因（基线模型）")
    print("=" * 70)
    print()

    eq, trades = strategy_core(df)
    attributions = trade_attribution(df, trades)

    # 按年份统计
    yearly_pnl = {}
    for t in attributions:
        if 'entry_time' in t:
            year = t['entry_time'].year
            if year not in yearly_pnl:
                yearly_pnl[year] = {'wins': 0, 'losses': 0, 'pnl': 0}
            if t['pnl'] > 0:
                yearly_pnl[year]['wins'] += 1
            else:
                yearly_pnl[year]['losses'] += 1
            yearly_pnl[year]['pnl'] += t['pnl'] * 100

    print("年度统计:")
    for year in sorted(yearly_pnl.keys()):
        y = yearly_pnl[year]
        total = y['wins'] + y['losses']
        wr = y['wins'] / total * 100 if total > 0 else 0
        print(f"  {year}: {total} trades | {y['wins']}W {y['losses']}L | WR: {wr:.0f}% | PnL: {y['pnl']:+.2f}%")

    # ── Walk-Forward OOS ──
    print()
    print("=" * 70)
    print("  Walk-Forward OOS")
    print("=" * 70)
    print()

    # 训练：2020-2023，测试：2024-2026
    df_train = df[df.index < '2024-01-01']
    df_test = df[df.index >= '2024-01-01']

    print(f"训练集: {len(df_train)} bars, {df_train.index[0]} ~ {df_train.index[-1]}")
    print(f"测试集: {len(df_test)} bars, {df_test.index[0]} ~ {df_test.index[-1]}")
    print()

    # 在训练集上测试
    eq_train, trades_train = strategy_core(df_train)
    metrics_train = calc_metrics(eq_train, len(trades_train))
    print(f"训练集:")
    print(f"  Return: {metrics_train['total_return']*100:.2f}% | Sharpe: {metrics_train['sharpe']:.2f} | MDD: {metrics_train['max_drawdown']*100:.1f}%")

    # 在测试集上测试
    eq_test, trades_test = strategy_core(df_test)
    metrics_test = calc_metrics(eq_test, len(trades_test))
    print(f"测试集:")
    print(f"  Return: {metrics_test['total_return']*100:.2f}% | Sharpe: {metrics_test['sharpe']:.2f} | MDD: {metrics_test['max_drawdown']*100:.1f}%")

    print()
    print("=" * 70)
    print("  完成")
    print("=" * 70)


if __name__ == '__main__':
    main()
