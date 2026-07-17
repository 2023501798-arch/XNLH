"""
Sprint 5.1: Strategy Repair

修复：
1. 入场改为下一根K线开盘价
2. 退出方式对比
3. 蒙特卡洛 10000 次
4. 按趋势强度分析入场
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


def load_data():
    df = load('BTC-USDT-SWAP', '4H')
    return df[df.index >= '2020-01-01'].copy()


def calc_atr(df, period=14):
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def run_backtest(df, exit_type='atr3', use_next_bar=True):
    """
    运行回测

    Args:
        exit_type: 'ma', 'atr3', 'atr4', 'atr5'
        use_next_bar: 是否用下一根K线开盘价入场
    """
    ma_fast = df['close'].rolling(20).mean()
    ma_slow = df['close'].rolling(100).mean()
    daily_ma = df['close'].rolling(200).mean()
    atr = calc_atr(df)

    equity = 10000
    position = 0
    entry_price = 0
    stop_loss = 0
    trades = []
    entry_idx = 0

    for i in range(200, len(df)):
        price = df['close'].iloc[i]
        open_price = df['open'].iloc[i]

        # 检查止损/退出
        if position > 0:
            pnl = (price - entry_price) / entry_price

            # 退出条件
            should_exit = False
            exit_reason = ''

            if exit_type == 'ma':
                # MA 退出
                if price < ma_slow.iloc[i]:
                    should_exit = True
                    exit_reason = 'ma_exit'
            elif exit_type.startswith('atr'):
                # ATR 止损
                atr_mult = int(exit_type[-1])
                if price <= stop_loss:
                    should_exit = True
                    exit_reason = 'atr_stop'

            if should_exit:
                equity *= (1 + pnl * 0.5 * 4)  # 50% pos, 4x leverage
                equity *= 0.9993  # 0.07% cost
                trades.append({
                    'entry_idx': entry_idx,
                    'exit_idx': i,
                    'entry_price': entry_price,
                    'exit_price': price,
                    'pnl': pnl,
                    'reason': exit_reason,
                })
                position = 0

            # 更新止损
            if position > 0 and exit_type.startswith('atr'):
                atr_mult = int(exit_type[-1])
                new_stop = price - atr.iloc[i] * atr_mult
                if new_stop > stop_loss:
                    stop_loss = new_stop

        # 检查开仓
        if position == 0:
            # 信号条件
            if (ma_fast.iloc[i] > ma_slow.iloc[i] and
                ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
                price > daily_ma.iloc[i]):

                # 入场价格
                if use_next_bar and i + 1 < len(df):
                    entry_price = df['open'].iloc[i + 1]
                    entry_idx = i + 1
                else:
                    entry_price = price
                    entry_idx = i

                position = 1
                equity *= 0.9993  # cost

                # 设置止损
                if exit_type.startswith('atr'):
                    atr_mult = int(exit_type[-1])
                    stop_loss = entry_price - atr.iloc[i] * atr_mult

    return equity, trades


def calc_stop_recovery(df, trades, atr_mult=3):
    """计算止损后恢复率"""
    atr = calc_atr(df)
    recovered = 0
    total_stops = 0

    for t in trades:
        if t.get('reason') == 'atr_stop':
            total_stops += 1
            exit_idx = t.get('exit_idx', 0)

            # 检查未来30根K线
            future_bars = 30
            if exit_idx + future_bars < len(df):
                future_prices = df['close'].iloc[exit_idx:exit_idx + future_bars]
                max_recovery = future_prices.max()

                # 如果价格回升超过入场价，说明止损太紧
                if max_recovery > t.get('entry_price', 0):
                    recovered += 1

    return total_stops, recovered


def monte_carlo_mdd(trades, n_simulations=10000):
    """蒙特卡洛 MDD 分析"""
    # 计算每笔交易收益
    returns = []
    for t in trades:
        pnl = t.get('pnl', 0)
        returns.append(pnl * 0.5 * 4)  # 50% pos, 4x leverage

    if not returns:
        return {}

    # 蒙特卡洛模拟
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


def entry_efficiency_by_trend(df, signals):
    """按趋势强度分析入场效率"""
    ma_slow = df['close'].rolling(100).mean()

    results = {'strong': [], 'normal': [], 'weak': []}

    for sig in signals:
        idx = sig['idx']
        entry_price = sig['price']

        # 趋势强度
        ma_val = ma_slow.iloc[idx]
        distance = (entry_price - ma_val) / ma_val if ma_val > 0 else 0

        if distance > 0.1:
            trend = 'strong'
        elif distance > 0.05:
            trend = 'normal'
        else:
            trend = 'weak'

        # 未来收益
        future_6h = df['close'].iloc[idx + 1] if idx + 1 < len(df) else None
        future_24h = df['close'].iloc[idx + 6] if idx + 6 < len(df) else None
        future_72h = df['close'].iloc[idx + 18] if idx + 18 < len(df) else None

        if future_6h and future_24h and future_72h:
            results[trend].append({
                'pnl_6h': (future_6h - entry_price) / entry_price * 100,
                'pnl_24h': (future_24h - entry_price) / entry_price * 100,
                'pnl_72h': (future_72h - entry_price) / entry_price * 100,
            })

    return results


def main():
    print("=" * 70)
    print("  Sprint 5.1: Strategy Repair")
    print("=" * 70)
    print()

    df = load_data()
    print(f"Data: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}")
    print()

    # ── Test 1: 入场改为下一根K线开盘价 ──
    print("=" * 70)
    print("  Test 1: Entry Price Fix")
    print("=" * 70)
    print()

    # 旧方式：收盘价入场
    eq_old, trades_old = run_backtest(df, exit_type='atr3', use_next_bar=False)
    print(f"Old (close price): Return {(eq_old/10000-1)*100:.2f}% | Trades: {len(trades_old)}")

    # 新方式：下一根K线开盘价入场
    eq_new, trades_new = run_backtest(df, exit_type='atr3', use_next_bar=True)
    print(f"New (next open):   Return {(eq_new/10000-1)*100:.2f}% | Trades: {len(trades_new)}")

    # ── Test 2: 退出方式对比 ──
    print()
    print("=" * 70)
    print("  Test 2: Exit Method Comparison")
    print("=" * 70)
    print()

    exit_methods = ['ma', 'atr3', 'atr4', 'atr5']
    results = []

    for method in exit_methods:
        eq, trades = run_backtest(df, exit_type=method, use_next_bar=True)
        total_stops, recovered = calc_stop_recovery(df, trades)

        result = {
            'method': method,
            'return': (eq/10000-1)*100,
            'trades': len(trades),
            'stops': total_stops,
            'recovered': recovered,
            'recovery_rate': recovered / total_stops * 100 if total_stops > 0 else 0,
        }
        results.append(result)

        print(f"{method.upper()}:")
        print(f"  Return: {result['return']:.2f}%")
        print(f"  Trades: {result['trades']}")
        print(f"  Stop triggers: {result['stops']}")
        print(f"  Recovery rate: {result['recovery_rate']:.1f}%")
        print()

    # ── Test 3: 蒙特卡洛 ──
    print("=" * 70)
    print("  Test 3: Monte Carlo (10000 runs)")
    print("=" * 70)
    print()

    # 用 ATR3 的交易结果
    eq_atr3, trades_atr3 = run_backtest(df, exit_type='atr3', use_next_bar=True)
    mc_results = monte_carlo_mdd(trades_atr3, n_simulations=10000)

    print(f"Original MDD: -22.1% (backtest)")
    print(f"Monte Carlo MDD:")
    print(f"  Median: -{mc_results['median']:.1f}%")
    print(f"  95th percentile: -{mc_results['p95']:.1f}%")
    print(f"  Worst: -{mc_results['worst']:.1f}%")

    if mc_results['p95'] < 40:
        print("  Risk assessment: ACCEPTABLE")
    else:
        print("  Risk assessment: HIGH RISK")

    # ── Test 4: 入场效率分析 ──
    print()
    print("=" * 70)
    print("  Test 4: Entry Efficiency by Trend Strength")
    print("=" * 70)
    print()

    # 生成信号
    ma_fast = df['close'].rolling(20).mean()
    ma_slow = df['close'].rolling(100).mean()
    daily_ma = df['close'].rolling(200).mean()

    signals = []
    for i in range(200, len(df)):
        if (ma_fast.iloc[i] > ma_slow.iloc[i] and
            ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
            df['close'].iloc[i] > daily_ma.iloc[i]):
            signals.append({'idx': i, 'price': df['close'].iloc[i]})

    efficiency = entry_efficiency_by_trend(df, signals)

    for trend in ['strong', 'normal', 'weak']:
        data = efficiency[trend]
        if data:
            avg_6h = np.mean([d['pnl_6h'] for d in data])
            avg_24h = np.mean([d['pnl_24h'] for d in data])
            avg_72h = np.mean([d['pnl_72h'] for d in data])
            print(f"{trend.upper()} ({len(data)} signals):")
            print(f"  6H:  {avg_6h:+.2f}%")
            print(f"  24H: {avg_24h:+.2f}%")
            print(f"  72H: {avg_72h:+.2f}%")
            print()

    print("=" * 70)
    print("  Sprint 5.1 Complete")
    print("=" * 70)


if __name__ == '__main__':
    main()
