"""
动态自适应 QQQ 策略

基于论文：Evaluating the Building Blocks of a Dynamically Adaptive Systematic Trading Strategy

原理：
1. 用 RSI + 波动率判断市场状态
2. 不同状态用不同策略
3. 动态调整仓位
"""

import sys
sys.path.insert(0, 'D:/lianghua/data_hub')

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
    return 100 - (100 / (1 + rs))


def calc_volatility(prices, period=20):
    """计算波动率"""
    return prices.pct_change().rolling(period).std() * np.sqrt(252)


def detect_regime(df):
    """
    检测市场状态

    用 RSI + 波动率 + 趋势判断：
    - Advance (上涨): RSI > 50, 波动率低, 价格 > MA
    - Decline (下跌): RSI < 50, 波动率高, 价格 < MA
    - Accumulation (吸筹): RSI 中性, 波动率低, 价格震荡
    - Distribution (派发): RSI 中性, 波动率高, 价格震荡
    """
    prices = df['close']
    rsi = calc_rsi(prices, 14)
    volatility = calc_volatility(prices, 20)
    ma = prices.rolling(50).mean()

    regimes = pd.Series('unknown', index=df.index)

    for i in range(50, len(df)):
        r = rsi.iloc[i]
        v = volatility.iloc[i]
        p = prices.iloc[i]
        m = ma.iloc[i]

        # 上涨趋势
        if r > 55 and p > m and v < 0.3:
            regimes.iloc[i] = 'advance'
        # 下跌趋势
        elif r < 45 and p < m and v > 0.25:
            regimes.iloc[i] = 'decline'
        # 吸筹（横盘低波动）
        elif 45 <= r <= 55 and v < 0.2:
            regimes.iloc[i] = 'accumulation'
        # 派发（横盘高波动）
        elif 45 <= r <= 55 and v >= 0.2:
            regimes.iloc[i] = 'distribution'
        else:
            # 默认用趋势判断
            if p > m:
                regimes.iloc[i] = 'advance'
            else:
                regimes.iloc[i] = 'decline'

    return regimes


def generate_signals(df, regimes):
    """根据市场状态生成信号"""
    prices = df['close']
    ma_fast = prices.rolling(20).mean()
    ma_slow = prices.rolling(50).mean()
    rsi = calc_rsi(prices, 14)

    signals = pd.Series(0, index=df.index)

    for i in range(50, len(df)):
        regime = regimes.iloc[i]

        if regime == 'advance':
            # 上涨趋势：做多
            # 快线上穿慢线 + RSI < 70
            if ma_fast.iloc[i] > ma_slow.iloc[i] and ma_fast.iloc[i-1] <= ma_slow.iloc[i-1]:
                if rsi.iloc[i] < 70:
                    signals.iloc[i] = 1

        elif regime == 'decline':
            # 下跌趋势：做空
            # 快线下穿慢线 + RSI > 30
            if ma_fast.iloc[i] < ma_slow.iloc[i] and ma_fast.iloc[i-1] >= ma_slow.iloc[i-1]:
                if rsi.iloc[i] > 30:
                    signals.iloc[i] = -1

        elif regime == 'accumulation':
            # 吸筹：低吸
            # RSI < 30 + 价格 < MA
            if rsi.iloc[i] < 30 and prices.iloc[i] < ma_slow.iloc[i]:
                signals.iloc[i] = 1

        elif regime == 'distribution':
            # 派发：高抛
            # RSI > 70 + 价格 > MA
            if rsi.iloc[i] > 70 and prices.iloc[i] > ma_slow.iloc[i]:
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

    # 检测市场状态
    regimes = detect_regime(df)

    # 生成信号
    signals = generate_signals(df, regimes)

    # 只用测试集
    test_signals = signals.iloc[split_idx:]
    test_df = df.iloc[split_idx:]
    test_regimes = regimes.iloc[split_idx:]

    # 统计各状态分布
    regime_counts = test_regimes.value_counts()
    print('市场状态分布:')
    for r, c in regime_counts.items():
        print(f'  {r}: {c} ({c/len(test_regimes)*100:.1f}%)')
    print()

    # 回测
    equity, trades = backtest(test_df, test_signals)

    # 统计
    wins = sum(1 for t in trades if t.get('pnl', 0) > 0)
    losses = sum(1 for t in trades if t.get('pnl', 0) < 0)
    total_trades = wins + losses

    print('=' * 50)
    print('  QQQ 动态自适应策略 (OOS)')
    print('=' * 50)
    print()
    print('参数: RSI + MA + 波动率状态检测')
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
