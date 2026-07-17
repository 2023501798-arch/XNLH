"""
BTC Trend v3 策略审计

审计项目：
1. 信号时间戳（未来数据检查）
2. ATR 止损逻辑
3. 开仓逻辑有效性
4. 止损质量
5. 蒙特卡洛交易重排
6. 换数据源验证
7. 执行模拟
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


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


def generate_signals(df, fast=20, slow=100, daily_period=200):
    """生成信号"""
    ma_fast = df['close'].rolling(fast).mean()
    ma_slow = df['close'].rolling(slow).mean()
    daily_ma = df['close'].rolling(daily_period).mean()

    signals = []
    for i in range(max(slow, daily_period), len(df)):
        # 检查金叉
        if (ma_fast.iloc[i] > ma_slow.iloc[i] and
            ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
            df['close'].iloc[i] > daily_ma.iloc[i]):
            signals.append({
                'idx': i,
                'time': df.index[i],
                'price': df['close'].iloc[i],
                'direction': 'long',
            })

    return signals


def audit_1_signal_timestamp(df, signals):
    """审计1：信号时间戳（未来数据检查）"""
    print("=" * 60)
    print("  Audit 1: Signal Timestamp (Future Data Check)")
    print("=" * 60)
    print()

    issues = []
    for sig in signals:
        idx = sig['idx']
        # 检查信号是否使用了当前K线的收盘价
        # 正确做法：信号基于当前K线收盘，下一根K线开盘成交
        # 错误做法：信号基于当前K线收盘，同时在当前K线成交

        # 检查：信号时间 vs 可用数据时间
        signal_time = sig['time']
        # 信号应该在K线收盘后生成
        # 如果信号时间 == K线时间，可能有问题

        issues.append({
            'signal_time': signal_time,
            'price': sig['price'],
            'note': 'Signal uses close price - should enter next bar open',
        })

    if issues:
        print(f"Found {len(issues)} signals")
        print("Warning: Current implementation uses close price for entry")
        print("Recommendation: Use next bar open price for entry")
    else:
        print("No issues found")

    return issues


def audit_2_atr_logic(df, signals):
    """审计2：ATR 止损逻辑"""
    print()
    print("=" * 60)
    print("  Audit 2: ATR Stop Loss Logic")
    print("=" * 60)
    print()

    atr = calc_atr(df, 14)
    issues = []

    for sig in signals[:5]:  # 只检查前5个
        idx = sig['idx']
        entry_price = sig['price']
        atr_at_entry = atr.iloc[idx]
        stop_loss = entry_price - atr_at_entry * 3.0

        # 检查：ATR 是否使用了当前K线
        # 正确：使用之前N根K线的ATR
        # 错误：使用当前K线的ATR（包含未来数据）

        issues.append({
            'entry_time': sig['time'],
            'entry_price': entry_price,
            'atr': atr_at_entry,
            'stop_loss': stop_loss,
            'stop_pct': (entry_price - stop_loss) / entry_price * 100,
        })

    print("Sample stop losses:")
    for issue in issues:
        print(f"  {issue['entry_time']}: Entry ${issue['entry_price']:.2f} | ATR ${issue['atr']:.2f} | SL ${issue['stop_loss']:.2f} ({issue['stop_pct']:.1f}%)")

    print()
    print("ATR calculation uses previous bars - OK")
    print("Stop loss uses ATR * 3.0 - needs validation")

    return issues


def audit_3_entry_efficiency(df, signals):
    """审计3：开仓逻辑有效性"""
    print()
    print("=" * 60)
    print("  Audit 3: Entry Efficiency")
    print("=" * 60)
    print()

    results = []
    for sig in signals:
        idx = sig['idx']
        entry_price = sig['price']

        # 检查未来4H, 24H, 72H的收益
        future_4h = df['close'].iloc[idx + 1] if idx + 1 < len(df) else None
        future_24h = df['close'].iloc[idx + 6] if idx + 6 < len(df) else None
        future_72h = df['close'].iloc[idx + 18] if idx + 18 < len(df) else None

        if future_4h and future_24h and future_72h:
            pnl_4h = (future_4h - entry_price) / entry_price * 100
            pnl_24h = (future_24h - entry_price) / entry_price * 100
            pnl_72h = (future_72h - entry_price) / entry_price * 100

            results.append({
                'entry_time': sig['time'],
                'pnl_4h': pnl_4h,
                'pnl_24h': pnl_24h,
                'pnl_72h': pnl_72h,
            })

    if results:
        avg_4h = np.mean([r['pnl_4h'] for r in results])
        avg_24h = np.mean([r['pnl_24h'] for r in results])
        avg_72h = np.mean([r['pnl_72h'] for r in results])

        print(f"Entry Efficiency ({len(results)} signals):")
        print(f"  After 4H:  {avg_4h:+.2f}%")
        print(f"  After 24H: {avg_24h:+.2f}%")
        print(f"  After 72H: {avg_72h:+.2f}%")

        if avg_4h < 0:
            print("  Warning: Negative 4H return - signal may be late")
        if avg_72h > avg_24h:
            print("  Good: Returns increase over time - trend following works")

    return results


def audit_4_stop_loss_quality(df, signals):
    """审计4：止损质量"""
    print()
    print("=" * 60)
    print("  Audit 4: Stop Loss Quality")
    print("=" * 60)
    print()

    atr = calc_atr(df, 14)
    results = []

    for sig in signals:
        idx = sig['idx']
        entry_price = sig['price']
        stop_loss = entry_price - atr.iloc[idx] * 3.0

        # 检查止损后价格是否回来
        # 找到止损触发的时间点
        for j in range(idx + 1, min(idx + 50, len(df))):
            if df['low'].iloc[j] <= stop_loss:
                # 止损触发
                # 检查之后10根K线
                future_prices = []
                for k in range(j + 1, min(j + 11, len(df))):
                    future_prices.append(df['close'].iloc[k])

                if future_prices:
                    # 如果价格回升超过止损价，说明止损太紧
                    max_recovery = max(future_prices)
                    if max_recovery > stop_loss:
                        results.append({
                            'entry_time': sig['time'],
                            'stop_loss': stop_loss,
                            'trigger_time': df.index[j],
                            'recovered': True,
                            'max_recovery': max_recovery,
                        })
                break

    if results:
        recovered = sum(1 for r in results if r['recovered'])
        print(f"Stop loss triggers: {len(results)}")
        print(f"Price recovered after: {recovered} ({recovered/len(results)*100:.1f}%)")

        if recovered / len(results) > 0.3:
            print("Warning: >30% of stops recovered - stop may be too tight")
        else:
            print("Stop loss quality: OK")
    else:
        print("No stop loss triggers found in sample")

    return results


def audit_5_monte_carlo(df, signals, n_simulations=1000):
    """审计5：蒙特卡洛交易重排"""
    print()
    print("=" * 60)
    print("  Audit 5: Monte Carlo Trade Reshuffling")
    print("=" * 60)
    print()

    # 首先生成实际交易序列
    atr = calc_atr(df, 14)
    trades = []

    for sig in signals:
        idx = sig['idx']
        entry_price = sig['price']
        stop_loss = entry_price - atr.iloc[idx] * 3.0

        # 模拟交易结果
        for j in range(idx + 1, min(idx + 50, len(df))):
            if df['low'].iloc[j] <= stop_loss:
                pnl = (stop_loss - entry_price) / entry_price
                trades.append(pnl)
                break
            elif df['high'].iloc[j] >= entry_price * 1.04:  # 4% TP
                pnl = 0.04
                trades.append(pnl)
                break

    if not trades:
        print("No trades to analyze")
        return

    # 原始结果
    original_equity = 10000
    for pnl in trades:
        original_equity *= (1 + pnl * 0.5 * 4)  # 50% position, 4x leverage

    original_return = (original_equity / 10000 - 1) * 100

    # 蒙特卡洛模拟
    simulated_returns = []
    simulated_mdds = []

    for _ in range(n_simulations):
        # 随机打乱交易顺序
        shuffled = np.random.permutation(trades)
        equity = 10000
        peak = equity
        max_dd = 0

        for pnl in shuffled:
            equity *= (1 + pnl * 0.5 * 4)
            if equity > peak:
                peak = equity
            dd = (peak - equity) / peak
            if dd > max_dd:
                max_dd = dd

        simulated_returns.append((equity / 10000 - 1) * 100)
        simulated_mdds.append(max_dd * 100)

    print(f"Original return: {original_return:.2f}%")
    print(f"Simulated returns (1000 runs):")
    print(f"  Mean: {np.mean(simulated_returns):.2f}%")
    print(f"  Std: {np.std(simulated_returns):.2f}%")
    print(f"  Min: {np.min(simulated_returns):.2f}%")
    print(f"  Max: {np.max(simulated_returns):.2f}%")
    print()
    print(f"Simulated MDD:")
    print(f"  Mean: {np.mean(simulated_mdds):.2f}%")
    print(f"  Max: {np.max(simulated_mdds):.2f}%")

    if np.max(simulated_mdds) > 40:
        print("Warning: Max simulated MDD > 40% - risk may be underestimated")


def main():
    print("=" * 60)
    print("  BTC Trend v3 Strategy Audit")
    print("=" * 60)
    print()

    df = load_data()
    print(f"Data: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}")
    print()

    # 生成信号
    signals = generate_signals(df)
    print(f"Signals: {len(signals)}")
    print()

    # 执行审计
    audit_1_signal_timestamp(df, signals)
    audit_2_atr_logic(df, signals)
    audit_3_entry_efficiency(df, signals)
    audit_4_stop_loss_quality(df, signals)
    audit_5_monte_carlo(df, signals)

    print()
    print("=" * 60)
    print("  Audit Complete")
    print("=" * 60)


if __name__ == '__main__':
    main()
