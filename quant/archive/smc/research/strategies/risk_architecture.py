"""
Sprint 6: Risk Architecture

Base: MA20/100, Next open, MA exit, MA slope filter
Test:
A: 部分退出 50%
B: 组合回撤保护 10/20/30%
C: 极端波动降低仓位
D: QQQ 日线验证
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


def load_data(symbol='BTC-USDT-SWAP', timeframe='4H', start='2020-01-01'):
    df = load(symbol, timeframe)
    return df[df.index >= start].copy()


def calc_atr(df, period=14):
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def calc_metrics(equity_series, trades):
    """计算指标"""
    returns = equity_series.pct_change().dropna()
    if len(returns) == 0 or equity_series.iloc[-1] == 0:
        return {}

    total_return = (equity_series.iloc[-1] / equity_series.iloc[0] - 1)
    n_years = len(returns) / (365 * 24 / 4)  # 4H bars per year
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
        'trades': len(trades),
    }


def monte_carlo_mdd(trades, n_simulations=10000):
    """蒙特卡洛 MDD"""
    returns = [t.get('pnl', 0) * 0.5 * 4 for t in trades]  # 50% pos, 4x leverage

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


# ── 基线策略 ──
def strategy_base(df, use_slope=True):
    """基线：MA20/100 + MA exit + MA slope filter"""
    ma_fast = df['close'].rolling(20).mean()
    ma_slow = df['close'].rolling(100).mean()
    daily_ma = df['close'].rolling(200).mean()

    equity = 10000
    position = 0
    entry_price = 0
    trades = []
    equity_curve = pd.Series(dtype=float)

    for i in range(200, len(df)):
        price = df['close'].iloc[i]

        # 退出
        if position > 0:
            pnl = (price - entry_price) / entry_price
            if price < ma_slow.iloc[i]:
                equity *= (1 + pnl * 0.5 * 4)
                equity *= 0.9993
                trades.append({'pnl': pnl, 'exit_idx': i})
                position = 0

        # 入场
        if position == 0:
            if (ma_fast.iloc[i] > ma_slow.iloc[i] and
                ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
                price > daily_ma.iloc[i]):

                # MA slope filter
                if use_slope:
                    ma_val = ma_slow.iloc[i]
                    ma_prev = ma_slow.iloc[i - 10]
                    slope = (ma_val - ma_prev) / ma_prev if ma_prev > 0 else 0
                    if slope <= 0:
                        continue

                entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                position = 1
                equity *= 0.9993

        equity_curve[df.index[i]] = equity

    return equity_curve, trades


# ── 实验 A：部分退出 ──
def strategy_partial_exit(df):
    """部分退出：趋势减弱时退出 50%"""
    ma_fast = df['close'].rolling(20).mean()
    ma_slow = df['close'].rolling(100).mean()
    daily_ma = df['close'].rolling(200).mean()

    equity = 10000
    position_size = 0  # 0-1
    entry_price = 0
    trades = []
    equity_curve = pd.Series(dtype=float)
    exited_partial = False

    for i in range(200, len(df)):
        price = df['close'].iloc[i]

        # 退出逻辑
        if position_size > 0:
            pnl = (price - entry_price) / entry_price

            # 完全退出：价格跌破慢线
            if price < ma_slow.iloc[i]:
                equity *= (1 + pnl * position_size * 4)
                equity *= 0.9993
                trades.append({'pnl': pnl, 'exit_idx': i, 'type': 'full'})
                position_size = 0
                exited_partial = False
            # 部分退出：快线下穿慢线（还没完全跌破）
            elif not exited_partial and ma_fast.iloc[i] < ma_slow.iloc[i] and ma_fast.iloc[i-1] >= ma_slow.iloc[i-1]:
                # 退出 50%
                equity *= (1 + pnl * position_size * 0.5 * 4)
                equity *= 0.9993
                position_size *= 0.5
                exited_partial = True
                trades.append({'pnl': pnl, 'exit_idx': i, 'type': 'partial'})

        # 入场
        if position_size == 0:
            if (ma_fast.iloc[i] > ma_slow.iloc[i] and
                ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
                price > daily_ma.iloc[i]):

                # MA slope filter
                ma_val = ma_slow.iloc[i]
                ma_prev = ma_slow.iloc[i - 10]
                slope = (ma_val - ma_prev) / ma_prev if ma_prev > 0 else 0
                if slope <= 0:
                    continue

                entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                position_size = 1.0
                exited_partial = False
                equity *= 0.9993

        equity_curve[df.index[i]] = equity

    return equity_curve, trades


# ── 实验 B：回撤保护 ──
def strategy_drawdown_protection(df, dd_threshold=0.20):
    """组合回撤保护"""
    ma_fast = df['close'].rolling(20).mean()
    ma_slow = df['close'].rolling(100).mean()
    daily_ma = df['close'].rolling(200).mean()

    equity = 10000
    peak = equity
    position = 0
    entry_price = 0
    trades = []
    equity_curve = pd.Series(dtype=float)
    position_scale = 1.0  # 仓位缩放

    for i in range(200, len(df)):
        price = df['close'].iloc[i]

        # 更新峰值和回撤
        if equity > peak:
            peak = equity
        drawdown = (peak - equity) / peak

        # 回撤保护：回撤超过阈值时减仓
        if drawdown > dd_threshold:
            position_scale = 0.5
        elif drawdown > dd_threshold * 0.5:
            position_scale = 0.75
        else:
            position_scale = 1.0

        # 退出
        if position > 0:
            pnl = (price - entry_price) / entry_price
            if price < ma_slow.iloc[i]:
                equity *= (1 + pnl * 0.5 * 4 * position_scale)
                equity *= 0.9993
                trades.append({'pnl': pnl, 'exit_idx': i})
                position = 0

        # 入场
        if position == 0:
            if (ma_fast.iloc[i] > ma_slow.iloc[i] and
                ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
                price > daily_ma.iloc[i]):

                ma_val = ma_slow.iloc[i]
                ma_prev = ma_slow.iloc[i - 10]
                slope = (ma_val - ma_prev) / ma_prev if ma_prev > 0 else 0
                if slope <= 0:
                    continue

                entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                position = 1
                equity *= 0.9993

        equity_curve[df.index[i]] = equity

    return equity_curve, trades


# ── 实验 C：极端波动降低仓位 ──
def strategy_vol_circuit_breaker(df, vol_threshold=0.90):
    """极端波动降低仓位"""
    ma_fast = df['close'].rolling(20).mean()
    ma_slow = df['close'].rolling(100).mean()
    daily_ma = df['close'].rolling(200).mean()
    atr = calc_atr(df)

    # ATR 百分位
    atr_pct = atr.rolling(200).rank(pct=True)

    equity = 10000
    position = 0
    entry_price = 0
    trades = []
    equity_curve = pd.Series(dtype=float)
    position_scale = 1.0

    for i in range(200, len(df)):
        price = df['close'].iloc[i]

        # 波动率过滤
        if atr_pct.iloc[i] > vol_threshold:
            position_scale = 0.5  # 高波动减仓
        else:
            position_scale = 1.0

        # 退出
        if position > 0:
            pnl = (price - entry_price) / entry_price
            if price < ma_slow.iloc[i]:
                equity *= (1 + pnl * 0.5 * 4 * position_scale)
                equity *= 0.9993
                trades.append({'pnl': pnl, 'exit_idx': i})
                position = 0

        # 入场
        if position == 0:
            if (ma_fast.iloc[i] > ma_slow.iloc[i] and
                ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
                price > daily_ma.iloc[i]):

                ma_val = ma_slow.iloc[i]
                ma_prev = ma_slow.iloc[i - 10]
                slope = (ma_val - ma_prev) / ma_prev if ma_prev > 0 else 0
                if slope <= 0:
                    continue

                entry_price = df['open'].iloc[i + 1] if i + 1 < len(df) else price
                position = 1
                equity *= 0.9993

        equity_curve[df.index[i]] = equity

    return equity_curve, trades


def main():
    print("=" * 70)
    print("  Sprint 6: Risk Architecture")
    print("=" * 70)
    print()

    # ── BTC 测试 ──
    df = load_data('BTC-USDT-SWAP', '4H', '2020-01-01')
    print(f"BTC Data: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}")
    print()

    # 基线
    print("Running: Baseline (MA slope filter)...")
    eq, trades = strategy_base(df)
    metrics = calc_metrics(eq, trades)
    mc = monte_carlo_mdd(trades)
    print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}%")
    print(f"  MC MDD: median={mc['median']:.1f}% | 95%={mc['p95']:.1f}% | worst={mc['worst']:.1f}%")

    # 实验 A：部分退出
    print()
    print("Running: Partial Exit (50% on trend weakening)...")
    eq, trades = strategy_partial_exit(df)
    metrics = calc_metrics(eq, trades)
    mc = monte_carlo_mdd(trades)
    print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}%")
    print(f"  MC MDD: median={mc['median']:.1f}% | 95%={mc['p95']:.1f}%")

    # 实验 B：回撤保护
    for dd in [0.10, 0.20, 0.30]:
        print()
        print(f"Running: Drawdown Protection ({dd*100:.0f}%)...")
        eq, trades = strategy_drawdown_protection(df, dd_threshold=dd)
        metrics = calc_metrics(eq, trades)
        mc = monte_carlo_mdd(trades)
        print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}%")
        print(f"  MC MDD: median={mc['median']:.1f}% | 95%={mc['p95']:.1f}%")

    # 实验 C：极端波动
    print()
    print("Running: Volatility Circuit Breaker (90th percentile)...")
    eq, trades = strategy_vol_circuit_breaker(df, vol_threshold=0.90)
    metrics = calc_metrics(eq, trades)
    mc = monte_carlo_mdd(trades)
    print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}%")
    print(f"  MC MDD: median={mc['median']:.1f}% | 95%={mc['p95']:.1f}%")

    # ── QQQ 测试 ──
    print()
    print("=" * 70)
    print("  QQQ Daily Validation")
    print("=" * 70)
    print()

    df_qqq = load_data('QQQ-USDT-SWAP', '1D', '2020-01-01')
    print(f"QQQ Data: {len(df_qqq)} bars, {df_qqq.index[0]} ~ {df_qqq.index[-1]}")
    print()

    # QQQ 用日线，调整参数
    # MA20/100 on daily = MA20/100
    # Daily MA = MA200
    print("Running: QQQ Baseline...")
    eq, trades = strategy_base(df_qqq, use_slope=True)
    metrics = calc_metrics(eq, trades)
    mc = monte_carlo_mdd(trades)
    print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}%")
    print(f"  MC MDD: median={mc['median']:.1f}% | 95%={mc['p95']:.1f}% | Trades: {metrics['trades']}")

    print()
    print("=" * 70)
    print("  Sprint 6 Complete")
    print("=" * 70)


if __name__ == '__main__':
    main()
