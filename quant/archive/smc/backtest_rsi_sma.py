"""
RSI + SMA 策略回测

基于论文：Sentiment-Aware Mean-Variance Portfolio Optimization
简化版：只用 RSI + SMA，不做情绪分析，只做 BTC
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


def calc_rsi(prices, period=14):
    """计算 RSI"""
    delta = prices.diff()
    gain = (delta.where(delta > 0, 0)).rolling(period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(period).mean()
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    return rsi


def calc_sma(prices, period=20):
    """计算 SMA"""
    return prices.rolling(period).mean()


def generate_signals(df, rsi_period=14, sma_period=20):
    """生成信号"""
    prices = df['close']

    rsi = calc_rsi(prices, rsi_period)
    sma = calc_sma(prices, sma_period)

    signals = pd.Series(0, index=df.index)

    for i in range(1, len(df)):
        # 做多：RSI < 30（超卖）+ 价格 > SMA（趋势向上）
        if rsi.iloc[i] < 30 and prices.iloc[i] > sma.iloc[i]:
            signals.iloc[i] = 1

        # 做空：RSI > 70（超买）+ 价格 < SMA（趋势向下）
        elif rsi.iloc[i] > 70 and prices.iloc[i] < sma.iloc[i]:
            signals.iloc[i] = -1

    return signals


def backtest(df, signals, sl_pct=0.02, tp_pct=0.04, pos_size=0.5, leverage=4.0):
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
    df = load('BTC-USDT-SWAP', '4H')
    print(f'数据: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}')

    # OOS 切分：前 70% 训练，后 30% 验证
    split_idx = int(len(df) * 0.7)
    df_train = df.iloc[:split_idx]
    df_test = df.iloc[split_idx:]

    print(f'训练集: {len(df_train)} bars')
    print(f'测试集: {len(df_test)} bars, {df_test.index[0]} ~ {df_test.index[-1]}')
    print()

    # 生成信号
    signals = generate_signals(df, rsi_period=14, sma_period=20)

    # 只用测试集
    test_signals = signals.iloc[split_idx:]
    test_df = df.iloc[split_idx:]

    # 回测
    equity, trades = backtest(test_df, test_signals)

    # 统计
    wins = sum(1 for t in trades if t.get('pnl', 0) > 0)
    losses = sum(1 for t in trades if t.get('pnl', 0) < 0)
    total_trades = wins + losses

    print('=' * 50)
    print('  RSI + SMA 策略回测 (OOS)')
    print('=' * 50)
    print()
    print(f'参数: RSI(14) + SMA(20)')
    print(f'止损: 2% | 止盈: 4% | 仓位: 50% | 杠杆: 4x')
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
