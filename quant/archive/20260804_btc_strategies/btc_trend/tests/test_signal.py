"""
信号一致性测试

验证新策略 (BTCTrendStrategy) 与旧逻辑 (hardening.py) 输出完全一致。

运行方式：
    cd D:\XNLH\quant
    python -m strategies.btc_trend.tests.test_signal
"""

import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from pathlib import Path

# 确保 quant 目录在 path 中
quant_dir = Path(__file__).parent.parent.parent.parent.resolve()
if str(quant_dir) not in sys.path:
    sys.path.insert(0, str(quant_dir))

# 数据加载
data_dir = Path(r'D:\XNLH\quant\data')
if str(data_dir) not in sys.path:
    sys.path.insert(0, str(data_dir))

import pandas as pd
import numpy as np

from strategies.btc_trend.strategy import BTCTrendStrategy
from strategies.btc_trend.rules import TrendRules, calc_atr


# ============================================================
# 旧逻辑（从 hardening.py 提取，保持完全一致）
# ============================================================

def old_generate_signals(df, fast=20, slow=100):
    """
    hardening.py 的信号生成逻辑（原封不动）

    返回: list of (idx, direction)
    """
    ma_fast = df['close'].rolling(fast).mean()
    ma_slow = df['close'].rolling(slow).mean()
    daily_ma = df['close'].rolling(200).mean()

    signals = []
    position = 0

    for i in range(max(slow, 200), len(df)):
        price = df['close'].iloc[i]

        # 退出逻辑
        if position != 0:
            if (position == 1 and price < ma_slow.iloc[i]) or \
               (position == -1 and price > ma_slow.iloc[i]):
                position = 0

        # 入场逻辑
        if position == 0:
            # MA slope filter
            ma_val = ma_slow.iloc[i]
            ma_prev = ma_slow.iloc[i - 10]
            slope = (ma_val - ma_prev) / ma_prev if ma_prev > 0 else 0
            if slope <= 0:
                continue

            signal_direction = 0

            if (ma_fast.iloc[i] > ma_slow.iloc[i] and
                ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
                price > daily_ma.iloc[i]):
                signal_direction = 1

            elif (ma_fast.iloc[i] < ma_slow.iloc[i] and
                  ma_fast.iloc[i-1] >= ma_slow.iloc[i-1] and
                  price < daily_ma.iloc[i]):
                signal_direction = -1

            if signal_direction != 0:
                signals.append((i, signal_direction))
                position = signal_direction

    return signals


# ============================================================
# 新逻辑（BTCTrendStrategy）
# ============================================================

def new_generate_signals(df):
    """
    新策略的信号生成逻辑

    返回: list of (idx, direction)
    """
    strategy = BTCTrendStrategy()
    rules = strategy.rules
    indicators = rules.compute_indicators(df)

    signals = []
    position = 0
    stop_loss = 0.0

    for i in range(strategy.warmup_bars(), len(df)):
        state = rules.get_state(df, indicators, i)
        if state is None:
            continue

        # 检查出场
        if position != 0:
            exit_reason = rules.check_exit(state, position, 0, stop_loss)
            if exit_reason:
                position = 0

        # 检查入场
        if position == 0:
            direction = rules.check_entry(state)
            if direction is not None:
                signals.append((i, direction))
                position = direction
                if direction == 1:
                    stop_loss = state.price - state.atr * rules.atr_mult
                else:
                    stop_loss = state.price + state.atr * rules.atr_mult

        # 更新 trailing stop
        if position != 0:
            stop_loss = rules.update_stop_loss(state, position, stop_loss, 0)

    return signals


# ============================================================
# 主测试
# ============================================================

def main():
    print("=" * 70)
    print("  信号一致性测试：hardening.py vs BTCTrendStrategy")
    print("=" * 70)
    print()

    # 加载数据
    try:
        from query import load
        df = load('BTC-USDT-SWAP', '4H')
        df = df[df.index >= '2020-01-01'].copy()
    except Exception as e:
        print(f"数据加载失败: {e}")
        print("请确保 kelly/query.py 可用")
        return

    print(f"数据: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}")
    print()

    # 运行旧逻辑
    print("运行旧逻辑 (hardening.py)...")
    old_signals = old_generate_signals(df)
    print(f"  旧信号数: {len(old_signals)}")

    # 运行新逻辑
    print("运行新逻辑 (BTCTrendStrategy)...")
    new_signals = new_generate_signals(df)
    print(f"  新信号数: {len(new_signals)}")

    # 对比
    print()
    print("=" * 70)
    print("  信号对比")
    print("=" * 70)
    print()

    # 转换为 set 方便比较
    old_set = set(old_signals)
    new_set = set(new_signals)

    # 找差异
    only_old = old_set - new_set
    only_new = new_set - old_set
    common = old_set & new_set

    print(f"共同信号: {len(common)}")
    print(f"仅旧有:   {len(only_old)}")
    print(f"仅新有:   {len(only_new)}")

    if only_old:
        print()
        print("仅旧有的信号:")
        for idx, direction in sorted(only_old):
            ts = df.index[idx]
            price = df['close'].iloc[idx]
            print(f"  {ts} | {'LONG' if direction == 1 else 'SHORT'} | price={price:.2f} | idx={idx}")

    if only_new:
        print()
        print("仅新有的信号:")
        for idx, direction in sorted(only_new):
            ts = df.index[idx]
            price = df['close'].iloc[idx]
            print(f"  {ts} | {'LONG' if direction == 1 else 'SHORT'} | price={price:.2f} | idx={idx}")

    # 一致性判断
    print()
    if not only_old and not only_new:
        print("  [PASS] 信号完全一致")
    else:
        print("  [FAIL] 信号不一致，需要排查")

    # 输出所有信号明细
    print()
    print("=" * 70)
    print("  信号明细（旧逻辑）")
    print("=" * 70)
    for idx, direction in sorted(old_signals):
        ts = df.index[idx]
        price = df['close'].iloc[idx]
        print(f"  {ts} | {'LONG' if direction == 1 else 'SHORT'} | price={price:.2f}")


if __name__ == '__main__':
    main()
