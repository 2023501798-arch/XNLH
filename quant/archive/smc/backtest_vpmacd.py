"""
VP-MACD (Volume-Price-Adjusted MACD) 策略回测

基于论文：A Volume-Price-Adjusted MACD Trading Strategy with Sensitivity Calibration for U.S. Equity Indices

适用于：QQQ (Nasdaq-100)
"""

import sys
sys.path.insert(0, 'D:/lianghua/data_hub')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


def calc_vwap(df, period=20):
    """计算 VWAP"""
    typical_price = (df['high'] + df['low'] + df['close']) / 3
    volume = df['vol']
    vwap = (typical_price * volume).rolling(period).sum() / volume.rolling(period).sum()
    return vwap


def calc_atr(df, period=14):
    """计算 ATR"""
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift())
    low_close = abs(df['low'] - df['close'].shift())
    true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return true_range.rolling(period).mean()


def calc_vp_macd(df, fast=12, slow=26, signal=9, sensitivity=1.0):
    """
    计算 VP-MACD

    改进点：
    1. 成交量加权 — 大成交量时 MACD 更敏感
    2. 波动率调整 — 高波动时信号更早
    3. 灵敏度参数 — 控制入场时机
    """
    close = df['close']
    volume = df['vol']
    atr = calc_atr(df, 14)

    # 成交量加权价格
    vol_weight = volume / volume.rolling(20).mean()
    vol_weight = vol_weight.clip(0.5, 2.0)  # 限制范围
    adjusted_price = close * vol_weight

    # 计算 MACD
    ema_fast = adjusted_price.ewm(span=fast).mean()
    ema_slow = adjusted_price.ewm(span=slow).mean()
    macd = ema_fast - ema_slow
    macd_signal = macd.ewm(span=signal).mean()
    macd_hist = macd - macd_signal

    # 波动率调整
    atr_ratio = atr / close
    volatility_factor = 1 + (atr_ratio - atr_ratio.rolling(50).mean()) * 10
    volatility_factor = volatility_factor.clip(0.5, 2.0)

    # 灵敏度调整后的 MACD
    adjusted_hist = macd_hist * volatility_factor * sensitivity

    return macd, macd_signal, adjusted_hist


def generate_signals(df, sensitivity=1.2):
    """生成信号"""
    macd, macd_signal, adjusted_hist = calc_vp_macd(df, sensitivity=sensitivity)

    signals = pd.Series(0, index=df.index)

    for i in range(1, len(df)):
        # 做多：MACD 上穿信号线 + 调整后柱状图为正
        if macd.iloc[i] > macd_signal.iloc[i] and macd.iloc[i-1] <= macd_signal.iloc[i-1]:
            if adjusted_hist.iloc[i] > 0:
                signals.iloc[i] = 1

        # 做空：MACD 下穿信号线 + 调整后柱状图为负
        elif macd.iloc[i] < macd_signal.iloc[i] and macd.iloc[i-1] >= macd_signal.iloc[i-1]:
            if adjusted_hist.iloc[i] < 0:
                signals.iloc[i] = -1

    return signals


def backtest(df, signals, sl_pct=0.03, tp_pct=0.06, pos_size=0.5, leverage=2.0):
    """回测"""
    equity = 10000
    position = 0
    entry_price = 0
    trades = []

    for i in range(1, len(df)):
        price = df['close'].iloc[i]

        # 有持仓
        if position != 0:
            if position == 1:
                pnl_pct = (price - entry_price) / entry_price
            else:
                pnl_pct = (entry_price - price) / entry_price

            # 止损/止盈
            if pnl_pct <= -sl_pct or pnl_pct >= tp_pct:
                trade_pnl = pnl_pct * pos_size * leverage
                equity *= (1 + trade_pnl)
                trades.append({
                    'exit_idx': i,
                    'exit_price': price,
                    'pnl': pnl_pct,
                    'reason': 'SL' if pnl_pct < 0 else 'TP'
                })
                position = 0

        # 无持仓，检查信号
        if position == 0 and signals.iloc[i] != 0:
            position = signals.iloc[i]
            entry_price = price
            trades.append({
                'entry_idx': i,
                'entry_price': price,
                'direction': 'Long' if position > 0 else 'Short'
            })

    return equity, trades


def main():
    # 加载数据
    df = load('QQQ-USDT-SWAP', '1D')
    print(f'数据: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}')

    # OOS 切分：前 70% 训练，后 30% 验证
    split_idx = int(len(df) * 0.7)
    df_train = df.iloc[:split_idx]
    df_test = df.iloc[split_idx:]

    print(f'训练集: {len(df_train)} bars, {df_train.index[0]} ~ {df_train.index[-1]}')
    print(f'测试集: {len(df_test)} bars, {df_test.index[0]} ~ {df_test.index[-1]}')
    print()

    # 生成信号
    signals = generate_signals(df, sensitivity=1.2)

    # 只用测试集
    test_signals = signals.iloc[split_idx:]
    test_df = df.iloc[split_idx:]

    # 统计信号
    long_signals = (test_signals == 1).sum()
    short_signals = (test_signals == -1).sum()
    print(f'信号: {long_signals} 多, {short_signals} 空')
    print()

    # 回测
    equity, trades = backtest(test_df, test_signals)

    # 统计
    wins = sum(1 for t in trades if t.get('pnl', 0) > 0)
    losses = sum(1 for t in trades if t.get('pnl', 0) < 0)
    total_trades = wins + losses

    print('=' * 50)
    print('  VP-MACD 策略回测 (QQQ OOS)')
    print('=' * 50)
    print()
    print('参数: VP-MACD(12,26,9) + 灵敏度1.2')
    print('止损: 3% | 止盈: 6% | 仓位: 50% | 杠杆: 2x')
    print()
    print(f'收益: {(equity/10000 - 1)*100:.2f}%')
    print(f'交易次数: {total_trades}')
    if total_trades > 0:
        print(f'胜率: {wins/total_trades*100:.1f}%')
    print()

    # 最近交易
    if trades:
        print('最近 5 笔:')
        for t in trades[-5:]:
            if 'entry_price' in t:
                print(f'  入场: ${t["entry_price"]:.2f} ({t["direction"]})')
            elif 'exit_price' in t:
                print(f'  出场: ${t["exit_price"]:.2f} | PnL: {t["pnl"]*100:.2f}% | {t["reason"]}')


if __name__ == '__main__':
    main()
