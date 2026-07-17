"""
Sprint 11: BTC Intraday Trend Pullback

数据：BTC 15m + 4H
过滤：4H 趋势方向
入场：15m 回调恢复
退出：ATR / 时间
测试：EMA10/20/50
"""

import sys
sys.path.insert(0, 'D:/lianghua/data_hub')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


INITIAL_CAPITAL = 10000
TOTAL_COST = 0.0015  # 0.15% per trade (open + close = 0.3%)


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
    n_days = len(returns) / (24 * 4)  # 15m bars per day
    sharpe = returns.mean() / returns.std() * np.sqrt(24 * 4 * 365) if returns.std() > 0 else 0
    peak = equity_curve.cummax()
    drawdown = (equity_curve - peak) / peak
    max_dd = drawdown.min()

    trades_per_day = len(trades) / n_days if n_days > 0 else 0
    wins = [t for t in trades if t.get('pnl', 0) > 0]
    losses = [t for t in trades if t.get('pnl', 0) <= 0]
    win_rate = len(wins) / len(trades) * 100 if trades else 0

    total_win = sum(t['pnl'] for t in wins) if wins else 0
    total_loss = abs(sum(t['pnl'] for t in losses)) if losses else 0
    pf = total_win / total_loss if total_loss > 0 else float('inf')

    avg_hold = np.mean([t.get('hold_bars', 0) for t in trades]) if trades else 0

    return {
        'total_return': total_return,
        'sharpe': sharpe,
        'max_drawdown': max_dd,
        'trades': len(trades),
        'trades_per_day': trades_per_day,
        'win_rate': win_rate,
        'profit_factor': pf,
        'avg_hold_bars': avg_hold,
        'avg_hold_hours': avg_hold * 0.25,  # 15m bars
    }


def strategy_trend_pullback(df_15m, df_4h, ema_period=20):
    """
    趋势回调策略

    4H 趋势决定方向
    15m 回调到 EMA 后反弹入场
    """
    # 4H 趋势
    ma_4h = df_4h['close'].rolling(20).mean()
    daily_ma_4h = df_4h['close'].rolling(200).mean()

    # 15m 指标
    ema_15m = df_15m['close'].ewm(span=ema_period).mean()
    atr_15m = calc_atr(df_15m, 14)

    equity = INITIAL_CAPITAL
    equity_curve = pd.Series(dtype=float)
    position = 0
    entry_price = 0
    entry_idx = 0
    stop_loss = 0
    trades = []

    for i in range(max(200, ema_period), len(df_15m)):
        price = df_15m['close'].iloc[i]
        ema = ema_15m.iloc[i]
        atr = atr_15m.iloc[i]

        # 找到对应的 4H 数据
        current_time = df_15m.index[i]
        # 4H bar 是每4小时一根
        # 找到最新的 4H bar
        mask = df_4h.index <= current_time
        if mask.any():
            idx_4h = mask.sum() - 1
            ma_4h_val = ma_4h.iloc[idx_4h]
            daily_ma_val = daily_ma_4h.iloc[idx_4h]
            price_4h = df_4h['close'].iloc[idx_4h]
        else:
            continue

        # 4H 趋势判断
        is_bullish = price_4h > ma_4h_val and price_4h > daily_ma_val
        is_bearish = price_4h < ma_4h_val and price_4h < daily_ma_val

        # 退出逻辑
        if position != 0:
            pnl = (price - entry_price) / entry_price * position

            # 止损
            if (position == 1 and price <= stop_loss) or \
               (position == -1 and price >= stop_loss):
                equity *= (1 + pnl * 0.5 * 4)  # 50% pos, 4x leverage
                equity *= (1 - TOTAL_COST)
                trades.append({'pnl': pnl * 0.5 * 4, 'hold_bars': i - entry_idx})
                position = 0

            # 时间退出（最大持仓 24h = 96 bars）
            elif i - entry_idx > 96:
                equity *= (1 + pnl * 0.5 * 4)
                equity *= (1 - TOTAL_COST)
                trades.append({'pnl': pnl * 0.5 * 4, 'hold_bars': i - entry_idx})
                position = 0

        # 入场逻辑
        if position == 0:
            # 做多：4H 看涨 + 15m 价格从下方穿越 EMA
            if (is_bullish and
                price > ema and
                df_15m['close'].iloc[i-1] <= ema_15m.iloc[i-1]):
                entry_price = df_15m['open'].iloc[i + 1] if i + 1 < len(df_15m) else price
                entry_idx = i
                position = 1
                stop_loss = entry_price - atr * 2  # 2x ATR 止损
                equity *= (1 - TOTAL_COST)

            # 做空：4H 看跌 + 15m 价格从上方穿越 EMA
            elif (is_bearish and
                  price < ema and
                  df_15m['close'].iloc[i-1] >= ema_15m.iloc[i-1]):
                entry_price = df_15m['open'].iloc[i + 1] if i + 1 < len(df_15m) else price
                entry_idx = i
                position = -1
                stop_loss = entry_price + atr * 2  # 2x ATR 止损
                equity *= (1 - TOTAL_COST)

        equity_curve[df_15m.index[i]] = equity

    return equity_curve, trades


def main():
    print("=" * 70)
    print("  Sprint 11: BTC Intraday Trend Pullback")
    print("=" * 70)
    print()

    # 加载数据
    df_15m = load('BTC-USDT-SWAP', '15m')
    df_4h = load('BTC-USDT-SWAP', '4H')

    print(f"15m: {len(df_15m)} bars, {df_15m.index[0]} ~ {df_15m.index[-1]}")
    print(f"4H:  {len(df_4h)} bars, {df_4h.index[0]} ~ {df_4h.index[-1]}")
    print()

    # 测试不同 EMA 周期
    for ema_period in [10, 20, 50]:
        print(f"Running: EMA{ema_period}...")
        eq, trades = strategy_trend_pullback(df_15m, df_4h, ema_period=ema_period)
        metrics = calc_metrics(eq, trades)

        print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}%")
        print(f"  Trades: {metrics['trades']} | Per day: {metrics['trades_per_day']:.1f} | Win rate: {metrics['win_rate']:.1f}%")
        print(f"  PF: {metrics['profit_factor']:.2f} | Avg hold: {metrics['avg_hold_hours']:.1f}h")
        print()

    print("=" * 70)
    print("  Sprint 11 Complete")
    print("=" * 70)


if __name__ == '__main__':
    main()
