"""
Sprint 10: BTC Intraday Baseline

数据：BTC 1H（先用这个，5m/15m 后面抓）
策略：Breakout, Mean Reversion, Volatility Expansion
执行：下一根K线开盘价
成本：0.1% 手续费 + 0.05% 滑点
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


INITIAL_CAPITAL = 10000
TOTAL_COST = 0.0015  # 0.15%


def load_data():
    df = load('BTC-USDT-SWAP', '1H')
    return df[df.index >= '2024-01-01'].copy()


def calc_atr(df, period=14):
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def calc_metrics(equity_curve, trades):
    """计算指标"""
    returns = equity_curve.pct_change().dropna()
    if len(returns) == 0:
        return {}

    total_return = (equity_curve.iloc[-1] / equity_curve.iloc[0] - 1)
    n_days = len(returns) / 24  # 1H bars per day
    sharpe = returns.mean() / returns.std() * np.sqrt(24 * 365) if returns.std() > 0 else 0
    peak = equity_curve.cummax()
    drawdown = (equity_curve - peak) / peak
    max_dd = drawdown.min()

    # 交易频率
    trades_per_day = len(trades) / (n_days) if n_days > 0 else 0

    # 盈亏统计
    wins = [t for t in trades if t.get('pnl', 0) > 0]
    losses = [t for t in trades if t.get('pnl', 0) <= 0]
    win_rate = len(wins) / len(trades) * 100 if trades else 0

    # Profit Factor
    total_win = sum(t['pnl'] for t in wins) if wins else 0
    total_loss = abs(sum(t['pnl'] for t in losses)) if losses else 0
    pf = total_win / total_loss if total_loss > 0 else float('inf')

    # 最大连续亏损
    max_consec_loss = 0
    current_streak = 0
    for t in trades:
        if t.get('pnl', 0) <= 0:
            current_streak += 1
            max_consec_loss = max(max_consec_loss, current_streak)
        else:
            current_streak = 0

    # 平均持仓时间
    avg_hold = np.mean([t.get('hold_bars', 0) for t in trades]) if trades else 0

    return {
        'total_return': total_return,
        'sharpe': sharpe,
        'max_drawdown': max_dd,
        'trades': len(trades),
        'trades_per_day': trades_per_day,
        'win_rate': win_rate,
        'profit_factor': pf,
        'max_consec_loss': max_consec_loss,
        'avg_hold_hours': avg_hold,
    }


# ── 策略 A: Momentum Breakout ──
def strategy_breakout(df, lookback=20):
    """动量突破"""
    equity = INITIAL_CAPITAL
    equity_curve = pd.Series(dtype=float)
    position = 0
    entry_price = 0
    entry_idx = 0
    trades = []

    for i in range(lookback, len(df)):
        price = df['close'].iloc[i]
        open_price = df['open'].iloc[i]

        # 计算过去 N 根的高低点
        high_n = df['high'].iloc[i-lookback:i].max()
        low_n = df['low'].iloc[i-lookback:i].min()

        # 退出
        if position != 0:
            pnl = (price - entry_price) / entry_price * position
            # 反向突破退出
            if (position == 1 and price < low_n) or (position == -1 and price > high_n):
                equity *= (1 + pnl * 0.5 * 4)  # 50% pos, 4x leverage
                equity *= (1 - TOTAL_COST)
                trades.append({'pnl': pnl * 0.5 * 4, 'hold_bars': i - entry_idx})
                position = 0

        # 入场
        if position == 0:
            # 突破高点做多
            if price > high_n:
                entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                entry_idx = i
                position = 1
                equity *= (1 - TOTAL_COST)
            # 突破低点做空
            elif price < low_n:
                entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                entry_idx = i
                position = -1
                equity *= (1 - TOTAL_COST)

        equity_curve[df.index[i]] = equity

    return equity_curve, trades


# ── 策略 B: Mean Reversion ──
def strategy_mean_reversion(df, ma_period=20, z_threshold=2.0):
    """均值回归"""
    ma = df['close'].rolling(ma_period).mean()
    std = df['close'].rolling(ma_period).std()
    z_score = (df['close'] - ma) / std

    equity = INITIAL_CAPITAL
    equity_curve = pd.Series(dtype=float)
    position = 0
    entry_price = 0
    entry_idx = 0
    trades = []

    for i in range(ma_period, len(df)):
        price = df['close'].iloc[i]
        z = z_score.iloc[i]

        # 退出
        if position != 0:
            pnl = (price - entry_price) / entry_price * position
            # 回归均值退出
            if (position == 1 and z > 0) or (position == -1 and z < 0):
                equity *= (1 + pnl * 0.5 * 4)
                equity *= (1 - TOTAL_COST)
                trades.append({'pnl': pnl * 0.5 * 4, 'hold_bars': i - entry_idx})
                position = 0

        # 入场
        if position == 0:
            # Z < -2 做多
            if z < -z_threshold:
                entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                entry_idx = i
                position = 1
                equity *= (1 - TOTAL_COST)
            # Z > 2 做空
            elif z > z_threshold:
                entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                entry_idx = i
                position = -1
                equity *= (1 - TOTAL_COST)

        equity_curve[df.index[i]] = equity

    return equity_curve, trades


# ── 策略 C: Volatility Expansion ──
def strategy_vol_expansion(df, atr_period=14, expansion_mult=1.5):
    """波动率扩张"""
    atr = calc_atr(df, atr_period)
    atr_ma = atr.rolling(50).mean()

    # 趋势判断
    ma_fast = df['close'].rolling(10).mean()
    ma_slow = df['close'].rolling(30).mean()

    equity = INITIAL_CAPITAL
    equity_curve = pd.Series(dtype=float)
    position = 0
    entry_price = 0
    entry_idx = 0
    trades = []

    for i in range(50, len(df)):
        price = df['close'].iloc[i]
        atr_val = atr.iloc[i]
        atr_avg = atr_ma.iloc[i]

        # 退出
        if position != 0:
            pnl = (price - entry_price) / entry_price * position
            # ATR 收缩退出
            if atr_val < atr_avg:
                equity *= (1 + pnl * 0.5 * 4)
                equity *= (1 - TOTAL_COST)
                trades.append({'pnl': pnl * 0.5 * 4, 'hold_bars': i - entry_idx})
                position = 0

        # 入场
        if position == 0:
            # ATR 扩张 + 方向确认
            if atr_val > atr_avg * expansion_mult:
                if ma_fast.iloc[i] > ma_slow.iloc[i]:
                    entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                    entry_idx = i
                    position = 1
                    equity *= (1 - TOTAL_COST)
                elif ma_fast.iloc[i] < ma_slow.iloc[i]:
                    entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                    entry_idx = i
                    position = -1
                    equity *= (1 - TOTAL_COST)

        equity_curve[df.index[i]] = equity

    return equity_curve, trades


def main():
    print("=" * 70)
    print("  Sprint 10: BTC Intraday Baseline")
    print("=" * 70)
    print()

    df = load_data()
    print(f"Data: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}")
    print(f"Cost: {TOTAL_COST*100:.2f}% per trade")
    print()

    # ── A: Breakout ──
    print("=" * 70)
    print("  A: Momentum Breakout")
    print("=" * 70)
    print()

    for lookback in [10, 20, 30]:
        eq, trades = strategy_breakout(df, lookback=lookback)
        metrics = calc_metrics(eq, trades)
        print(f"Lookback {lookback}:")
        print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}%")
        print(f"  Trades: {metrics['trades']} | Per day: {metrics['trades_per_day']:.1f} | Win rate: {metrics['win_rate']:.1f}%")
        print(f"  PF: {metrics['profit_factor']:.2f} | Max consec loss: {metrics['max_consec_loss']} | Avg hold: {metrics['avg_hold_hours']:.0f}h")
        print()

    # ── B: Mean Reversion ──
    print("=" * 70)
    print("  B: Mean Reversion")
    print("=" * 70)
    print()

    for z_threshold in [1.5, 2.0, 2.5]:
        eq, trades = strategy_mean_reversion(df, z_threshold=z_threshold)
        metrics = calc_metrics(eq, trades)
        print(f"Z-threshold {z_threshold}:")
        print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}%")
        print(f"  Trades: {metrics['trades']} | Per day: {metrics['trades_per_day']:.1f} | Win rate: {metrics['win_rate']:.1f}%")
        print(f"  PF: {metrics['profit_factor']:.2f} | Max consec loss: {metrics['max_consec_loss']} | Avg hold: {metrics['avg_hold_hours']:.0f}h")
        print()

    # ── C: Volatility Expansion ──
    print("=" * 70)
    print("  C: Volatility Expansion")
    print("=" * 70)
    print()

    for mult in [1.2, 1.5, 2.0]:
        eq, trades = strategy_vol_expansion(df, expansion_mult=mult)
        metrics = calc_metrics(eq, trades)
        print(f"Expansion {mult}x:")
        print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}%")
        print(f"  Trades: {metrics['trades']} | Per day: {metrics['trades_per_day']:.1f} | Win rate: {metrics['win_rate']:.1f}%")
        print(f"  PF: {metrics['profit_factor']:.2f} | Max consec loss: {metrics['max_consec_loss']} | Avg hold: {metrics['avg_hold_hours']:.0f}h")
        print()

    print("=" * 70)
    print("  Sprint 10 Complete")
    print("=" * 70)


if __name__ == '__main__':
    main()
