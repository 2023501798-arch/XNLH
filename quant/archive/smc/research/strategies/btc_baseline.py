"""
BTC 基线策略研究套件

策略：
1. Buy & Hold
2. MA200 Trend
3. Dual MA Grid (no optimization)
4. Volatility Targeting

数据：BTC 4H, 2020-01-01 ~ 至今
费用：0.05% 手续费 + 0.02% 滑点
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


# ── 统一参数 ──────────────────────────────────────
INITIAL_CAPITAL = 10000
FEE_RATE = 0.0005  # 0.05%
SLIPPAGE = 0.0002  # 0.02%
TOTAL_COST = FEE_RATE + SLIPPAGE  # 0.07%


def load_data():
    """加载 BTC 4H 数据"""
    df = load('BTC-USDT-SWAP', '4H')
    # 只取 2020 年之后
    df = df[df.index >= '2020-01-01'].copy()
    return df


def calc_returns(equity_series):
    """计算收益率序列"""
    return equity_series.pct_change().dropna()


def calc_metrics(equity_series, trades_count=0):
    """计算策略指标"""
    returns = calc_returns(equity_series)

    if len(returns) == 0 or equity_series.iloc[-1] == 0:
        return {}

    total_return = (equity_series.iloc[-1] / equity_series.iloc[0] - 1)
    n_years = len(returns) / (365 * 24 / 4)  # 4H bars per year
    cagr = (1 + total_return) ** (1 / n_years) - 1 if n_years > 0 else 0

    # 波动率（年化）
    vol = returns.std() * np.sqrt(365 * 24 / 4)

    # Sharpe
    sharpe = cagr / vol if vol > 0 else 0

    # 最大回撤
    peak = equity_series.cummax()
    drawdown = (equity_series - peak) / peak
    max_dd = drawdown.min()

    # 最差年份
    yearly_returns = returns.resample('YE').sum()
    worst_year = yearly_returns.min() if len(yearly_returns) > 0 else 0

    return {
        'total_return': total_return,
        'cagr': cagr,
        'volatility': vol,
        'sharpe': sharpe,
        'max_drawdown': max_dd,
        'worst_year': worst_year,
        'trades': trades_count,
    }


def apply_cost(equity, cost=TOTAL_COST):
    """应用交易成本"""
    return equity * (1 - cost)


# ── 策略 A: Buy & Hold ─────────────────────────────
def strategy_buy_hold(df):
    """买入持有"""
    equity = INITIAL_CAPITAL
    equity_curve = pd.Series(dtype=float)

    entry_price = df['close'].iloc[0]
    equity *= (1 - TOTAL_COST)  # 开仓成本

    for i in range(len(df)):
        current_price = df['close'].iloc[i]
        # 持仓盈亏
        pnl = (current_price - entry_price) / entry_price
        current_equity = equity * (1 + pnl)
        equity_curve[df.index[i]] = current_equity

    return equity_curve, 1  # 1 trade


# ── 策略 B: MA200 Trend ────────────────────────────
def strategy_ma_trend(df, period=200):
    """MA200 趋势跟踪"""
    ma = df['close'].rolling(period).mean()

    equity = INITIAL_CAPITAL
    equity_curve = pd.Series(dtype=float)
    position = 0
    entry_price = 0
    trades = 0

    for i in range(period, len(df)):
        price = df['close'].iloc[i]

        # 有持仓
        if position > 0:
            pnl = (price - entry_price) / entry_price
            current_equity = equity * (1 + pnl)
            equity_curve[df.index[i]] = current_equity

            # 价格跌破 MA，平仓
            if price < ma.iloc[i]:
                equity = apply_cost(equity * (1 + pnl))
                position = 0
                trades += 1

        # 无持仓
        else:
            equity_curve[df.index[i]] = equity

            # 价格突破 MA，开仓
            if price > ma.iloc[i]:
                position = 1
                entry_price = price
                equity = apply_cost(equity)
                trades += 1

    return equity_curve, trades


# ── 策略 C: Dual MA Grid ───────────────────────────
def strategy_dual_ma(df, fast=50, slow=200):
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

        # 有持仓
        if position > 0:
            pnl = (price - entry_price) / entry_price
            current_equity = equity * (1 + pnl)
            equity_curve[df.index[i]] = current_equity

            # 快线下穿慢线，平仓
            if ma_fast.iloc[i] < ma_slow.iloc[i] and ma_fast.iloc[i-1] >= ma_slow.iloc[i-1]:
                equity = apply_cost(equity * (1 + pnl))
                position = 0
                trades += 1

        # 无持仓
        else:
            equity_curve[df.index[i]] = equity

            # 快线上穿慢线，开仓
            if ma_fast.iloc[i] > ma_slow.iloc[i] and ma_fast.iloc[i-1] <= ma_slow.iloc[i-1]:
                position = 1
                entry_price = price
                equity = apply_cost(equity)
                trades += 1

    return equity_curve, trades


# ── 策略 D: Volatility Targeting ───────────────────
def strategy_vol_target(df, target_vol=0.15, lookback=20):
    """波动率目标策略"""
    returns = df['close'].pct_change()
    realized_vol = returns.rolling(lookback).std() * np.sqrt(365 * 24 / 4)

    equity = INITIAL_CAPITAL
    equity_curve = pd.Series(dtype=float)
    position_size = 0
    entry_price = 0
    trades = 0

    for i in range(lookback, len(df)):
        price = df['close'].iloc[i]
        vol = realized_vol.iloc[i]

        if vol > 0:
            # 计算目标仓位
            target_size = min(target_vol / vol, 1.0)
        else:
            target_size = 0

        # 有持仓
        if position_size > 0:
            pnl = (price - entry_price) / entry_price
            current_equity = equity * (1 + pnl * position_size)
            equity_curve[df.index[i]] = current_equity

            # 仓位调整
            if abs(target_size - position_size) > 0.1:
                # 平仓
                equity = apply_cost(equity * (1 + pnl * position_size))
                position_size = 0
                trades += 1

        # 无持仓
        else:
            equity_curve[df.index[i]] = equity

            # 开仓
            if target_size > 0.1:
                position_size = target_size
                entry_price = price
                equity = apply_cost(equity)
                trades += 1

    return equity_curve, trades


# ── 主程序 ─────────────────────────────────────────
def main():
    print("=" * 60)
    print("  BTC 基线策略研究套件")
    print("=" * 60)
    print()

    # 加载数据
    df = load_data()
    print(f"数据: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}")
    print(f"初始资金: ${INITIAL_CAPITAL:,.2f}")
    print(f"手续费: {FEE_RATE*100}% + 滑点: {SLIPPAGE*100}%")
    print()

    results = []

    # ── A: Buy & Hold ──
    print("Running: Buy & Hold...")
    eq, trades = strategy_buy_hold(df)
    metrics = calc_metrics(eq, trades)
    metrics['strategy'] = 'Buy & Hold'
    results.append(metrics)
    print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}%")

    # ── B: MA200 Trend ──
    print("Running: MA200 Trend...")
    eq, trades = strategy_ma_trend(df, period=200)
    metrics = calc_metrics(eq, trades)
    metrics['strategy'] = 'MA200 Trend'
    results.append(metrics)
    print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}% | Trades: {metrics['trades']}")

    # ── C: Dual MA Grid ──
    for fast, slow in [(20, 100), (50, 200), (100, 400)]:
        print(f"Running: Dual MA({fast},{slow})...")
        eq, trades = strategy_dual_ma(df, fast=fast, slow=slow)
        metrics = calc_metrics(eq, trades)
        metrics['strategy'] = f'Dual MA({fast},{slow})'
        results.append(metrics)
        print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}% | Trades: {metrics['trades']}")

    # ── D: Volatility Targeting ──
    print("Running: Volatility Targeting...")
    eq, trades = strategy_vol_target(df, target_vol=0.15, lookback=20)
    metrics = calc_metrics(eq, trades)
    metrics['strategy'] = 'Vol Target(15%)'
    results.append(metrics)
    print(f"  Return: {metrics['total_return']*100:.2f}% | Sharpe: {metrics['sharpe']:.2f} | MDD: {metrics['max_drawdown']*100:.1f}% | Trades: {metrics['trades']}")

    # ── 输出报告 ──
    print()
    print("=" * 60)
    print("  基线策略对比")
    print("=" * 60)
    print()
    print(f"{'Strategy':<20} {'Return':>8} {'CAGR':>8} {'Sharpe':>8} {'MDD':>8} {'Trades':>8} {'Worst Yr':>10}")
    print("-" * 80)
    for r in results:
        print(f"{r['strategy']:<20} {r['total_return']*100:>7.2f}% {r['cagr']*100:>7.2f}% {r['sharpe']:>8.2f} {r['max_drawdown']*100:>7.1f}% {r['trades']:>8} {r['worst_year']*100:>9.2f}%")

    # 保存结果
    report_path = Path('D:/XNLH/quant/research/reports/btc_baseline_report.md')
    with open(report_path, 'w') as f:
        f.write("# BTC 基线策略报告\n\n")
        f.write(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write(f"数据: BTC 4H, {df.index[0]} ~ {df.index[-1]}\n")
        f.write(f"初始资金: ${INITIAL_CAPITAL:,.2f}\n")
        f.write(f"手续费: {FEE_RATE*100}% + 滑点: {SLIPPAGE*100}%\n\n")
        f.write("## 结果\n\n")
        f.write("| Strategy | Return | CAGR | Sharpe | MDD | Trades | Worst Year |\n")
        f.write("|----------|--------|------|--------|-----|--------|------------|\n")
        for r in results:
            f.write(f"| {r['strategy']} | {r['total_return']*100:.2f}% | {r['cagr']*100:.2f}% | {r['sharpe']:.2f} | {r['max_drawdown']*100:.1f}% | {r['trades']} | {r['worst_year']*100:.2f}% |\n")
        f.write("\n## 结论\n\n")
        f.write("待分析...\n")

    print()
    print(f"报告已保存: {report_path}")


if __name__ == '__main__':
    main()
