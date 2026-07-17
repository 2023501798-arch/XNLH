"""
Sprint Hardening 2: 模拟真实运行

1. 交易台账生成
2. MAE/MFE 分析
3. Walk-Forward 测试
4. Paper Shadow 准备
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load
import json
import csv
from pathlib import Path


INITIAL_CAPITAL = 10000
TOTAL_COST = 0.0015
FUNDING_RATE = 0.0001  # 0.01% per 8h


def load_data(symbol, timeframe, start='2020-01-01'):
    try:
        df = load(symbol, timeframe)
        return df[df.index >= start].copy()
    except:
        return None


def calc_atr(df, period=14):
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def strategy_trend_hardened(df, fast=20, slow=100, funding_rate=0.0001):
    """BTC 趋势策略 - 加固版"""
    ma_fast = df['close'].rolling(fast).mean()
    ma_slow = df['close'].rolling(slow).mean()
    daily_ma = df['close'].rolling(200).mean()

    equity = INITIAL_CAPITAL
    position = 0
    entry_price = 0
    entry_idx = 0
    trades = []
    equity_curve = pd.Series(dtype=float)
    trade_id = 0

    for i in range(max(slow, 200), len(df)):
        price = df['close'].iloc[i]

        # 退出逻辑
        if position != 0:
            pnl = (price - entry_price) / entry_price * position

            if (position == 1 and price < ma_slow.iloc[i]) or \
               (position == -1 and price > ma_slow.iloc[i]):
                # 计算资金费
                hold_bars = i - entry_idx
                funding_cost = hold_bars / 8 * funding_rate * abs(position) * 4

                gross_pnl = pnl * 0.5 * 4
                net_pnl = gross_pnl - funding_cost - TOTAL_COST

                equity *= (1 + net_pnl)

                # 计算 MAE/MFE
                trade_slice = df.iloc[entry_idx:i+1]
                if position == 1:
                    mfe = (trade_slice['high'].max() - entry_price) / entry_price * 100
                    mae = (entry_price - trade_slice['low'].min()) / entry_price * 100
                else:
                    mfe = (entry_price - trade_slice['low'].min()) / entry_price * 100
                    mae = (trade_slice['high'].max() - entry_price) / entry_price * 100

                trade_id += 1
                trades.append({
                    'trade_id': trade_id,
                    'strategy': 'BTC_Trend',
                    'symbol': 'BTC-USDT-SWAP',
                    'direction': 'long' if position == 1 else 'short',
                    'signal_time': str(df.index[entry_idx]),
                    'entry_time': str(df.index[entry_idx]),
                    'entry_price': entry_price,
                    'exit_time': str(df.index[i]),
                    'exit_price': price,
                    'size': 0.5,
                    'leverage': 4,
                    'fee': TOTAL_COST,
                    'funding': funding_cost,
                    'gross_pnl': gross_pnl,
                    'net_pnl': net_pnl,
                    'mfe': mfe,
                    'mae': mae,
                    'exit_reason': 'ma_cross',
                    'hold_bars': i - entry_idx,
                })
                position = 0

        # 入场逻辑
        if position == 0:
            ma_val = ma_slow.iloc[i]
            ma_prev = ma_slow.iloc[i - 10]
            slope = (ma_val - ma_prev) / ma_prev if ma_prev > 0 else 0
            if slope <= 0:
                continue

            signal_generated = False
            signal_direction = 0

            if (ma_fast.iloc[i] > ma_slow.iloc[i] and
                ma_fast.iloc[i-1] <= ma_slow.iloc[i-1] and
                price > daily_ma.iloc[i]):
                signal_generated = True
                signal_direction = 1
            elif (ma_fast.iloc[i] < ma_slow.iloc[i] and
                  ma_fast.iloc[i-1] >= ma_slow.iloc[i-1] and
                  price < daily_ma.iloc[i]):
                signal_generated = True
                signal_direction = -1

            if signal_generated and i + 1 < len(df):
                entry_price = df['open'].iloc[i + 1]
                entry_idx = i + 1
                position = signal_direction
                equity *= (1 - TOTAL_COST)

        equity_curve[df.index[i]] = equity

    return equity_curve, trades


def main():
    print("=" * 70)
    print("  Sprint Hardening 2: 模拟真实运行")
    print("=" * 70)
    print()

    # ── 1. 交易台账生成 ──
    print("=" * 70)
    print("  1. 交易台账生成")
    print("=" * 70)
    print()

    df = load_data('BTC-USDT-SWAP', '4H', '2020-01-01')
    eq, trades = strategy_trend_hardened(df, funding_rate=FUNDING_RATE)

    # 保存为 CSV
    ledger_path = Path('D:/XNLH/quant/research/reports/trade_ledger.csv')
    ledger_path.parent.mkdir(parents=True, exist_ok=True)

    with open(ledger_path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=trades[0].keys())
        writer.writeheader()
        writer.writerows(trades)

    print(f"交易台账已保存: {ledger_path}")
    print(f"总交易: {len(trades)} 笔")

    # ── 2. MAE/MFE 分析 ──
    print()
    print("=" * 70)
    print("  2. MAE/MFE 分析")
    print("=" * 70)
    print()

    maes = [t['mae'] for t in trades]
    mfes = [t['mfe'] for t in trades]

    print(f"MAE (最大浮亏):")
    print(f"  平均: {np.mean(maes):.2f}%")
    print(f"  最大: {np.max(maes):.2f}%")
    print(f"  中位: {np.median(maes):.2f}%")
    print()
    print(f"MFE (最大浮盈):")
    print(f"  平均: {np.mean(mfes):.2f}%")
    print(f"  最大: {np.max(mfes):.2f}%")
    print(f"  中位: {np.median(mfes):.2f}%")

    # ── 3. Walk-Forward ──
    print()
    print("=" * 70)
    print("  3. Walk-Forward 测试")
    print("=" * 70)
    print()

    # 训练：2020-2024，测试：2025-2026
    df_train = df[df.index < '2025-01-01']
    df_test = df[df.index >= '2025-01-01']

    print(f"训练集: {len(df_train)} bars, {df_train.index[0]} ~ {df_train.index[-1]}")
    print(f"测试集: {len(df_test)} bars, {df_test.index[0]} ~ {df_test.index[-1]}")
    print()

    # 训练集
    eq_train, trades_train = strategy_trend_hardened(df_train, funding_rate=FUNDING_RATE)
    ret_train = (eq_train.iloc[-1] / eq_train.iloc[0] - 1) * 100
    wins_train = sum(1 for t in trades_train if t['net_pnl'] > 0)
    total_train = len(trades_train)
    wr_train = wins_train / total_train * 100 if total_train > 0 else 0

    print(f"训练集 (2020-2024):")
    print(f"  收益: {ret_train:.2f}% | 交易: {total_train} | 胜率: {wr_train:.1f}%")

    # 测试集
    eq_test, trades_test = strategy_trend_hardened(df_test, funding_rate=FUNDING_RATE)
    ret_test = (eq_test.iloc[-1] / eq_test.iloc[0] - 1) * 100
    wins_test = sum(1 for t in trades_test if t['net_pnl'] > 0)
    total_test = len(trades_test)
    wr_test = wins_test / total_test * 100 if total_test > 0 else 0

    print(f"测试集 (2025-2026):")
    print(f"  收益: {ret_test:.2f}% | 交易: {total_test} | 胜率: {wr_test:.1f}%")

    # ── 4. 总结 ──
    print()
    print("=" * 70)
    print("  4. 总结")
    print("=" * 70)
    print()

    # 计算完整指标
    total_return = (eq.iloc[-1] / eq.iloc[0] - 1) * 100
    returns = eq.pct_change().dropna()
    sharpe = returns.mean() / returns.std() * np.sqrt(365 * 24 / 4) if returns.std() > 0 else 0
    peak = eq.cummax()
    dd = (eq - peak) / peak
    max_dd = dd.min() * 100

    print(f"完整回测 (2020-2026):")
    print(f"  收益: {total_return:.2f}%")
    print(f"  Sharpe: {sharpe:.2f}")
    print(f"  MDD: {max_dd:.1f}%")
    print(f"  交易: {len(trades)}")
    print()

    # Top 5 交易贡献
    sorted_trades = sorted(trades, key=lambda x: x['net_pnl'], reverse=True)
    top5_pnl = sum(t['net_pnl'] for t in sorted_trades[:5])
    total_pnl = sum(t['net_pnl'] for t in trades)
    top5_pct = top5_pnl / total_pnl * 100 if total_pnl > 0 else 0

    print(f"Top 5 交易贡献: {top5_pct:.1f}% 总利润")

    print()
    print("=" * 70)
    print("  Hardening Sprint 2 Complete")
    print("=" * 70)


if __name__ == '__main__':
    main()
