"""
VWAP Bands + Multi-Timeframe 策略回测

OOS 测试：用前 70% 数据训练，后 30% 数据验证
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


def calc_vwap(df, period=20):
    """计算 VWAP 和 Bands"""
    typical_price = (df['high'] + df['low'] + df['close']) / 3
    volume = df['vol']

    # VWAP = 成交量加权平均价
    vwap = (typical_price * volume).rolling(period).sum() / volume.rolling(period).sum()

    # 标准差
    std = typical_price.rolling(period).std()

    # Bands
    upper = vwap + 2 * std
    lower = vwap - 2 * std

    return vwap, upper, lower


def get_daily_trend(df_4h):
    """获取日线趋势（用 200 EMA）"""
    # 聚合到日线
    df_daily = df_4h.resample('D').agg({
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
        'vol': 'sum'
    }).dropna()

    # 200 EMA
    ema_200 = df_daily['close'].ewm(span=200, adjust=False).mean()

    # 趋势判断
    trend = pd.Series(0, index=df_daily.index)
    trend[df_daily['close'] > ema_200] = 1   # 上升趋势
    trend[df_daily['close'] < ema_200] = -1  # 下降趋势

    # 映射回 4H
    trend_4h = trend.reindex(df_4h.index, method='ffill').fillna(0)

    return trend_4h


def generate_signals(df, vwap, upper, lower, trend):
    """生成信号"""
    signals = pd.Series(0, index=df.index)

    for i in range(1, len(df)):
        price = df['close'].iloc[i]
        prev_price = df['close'].iloc[i-1]
        vol = df['vol'].iloc[i]
        vol_ma = df['vol'].rolling(20).mean().iloc[i]

        # 成交量突增确认
        vol_spike = vol > vol_ma * 1.5

        # 做多：价格触及 VWAP 下轨 + 日线趋势向上 + 成交量确认
        if price <= lower.iloc[i] and trend.iloc[i] == 1 and vol_spike:
            # K线实体确认（不是插针）
            body = abs(df['close'].iloc[i] - df['open'].iloc[i])
            total = df['high'].iloc[i] - df['low'].iloc[i]
            if total > 0 and body / total > 0.5:
                signals.iloc[i] = 1

        # 做空：价格触及 VWAP 上轨 + 日线趋势向下 + 成交量确认
        elif price >= upper.iloc[i] and trend.iloc[i] == -1 and vol_spike:
            body = abs(df['close'].iloc[i] - df['open'].iloc[i])
            total = df['high'].iloc[i] - df['low'].iloc[i]
            if total > 0 and body / total > 0.5:
                signals.iloc[i] = -1

    return signals


def backtest(df, signals, sl_pct=0.02, tp_pct=0.04, pos_size=0.5, leverage=4.0):
    """简单回测"""
    equity = 10000
    position = 0  # 0=空仓, 1=多头, -1=空头
    entry_price = 0
    trades = []

    for i in range(1, len(df)):
        price = df['close'].iloc[i]

        # 有持仓
        if position != 0:
            # 计算盈亏
            if position == 1:
                pnl_pct = (price - entry_price) / entry_price
            else:
                pnl_pct = (entry_price - price) / entry_price

            # 检查止损/止盈
            if pnl_pct <= -sl_pct or pnl_pct >= tp_pct:
                # 平仓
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
                'direction': 'Long' if position == 1 else 'Short'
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

    print(f'训练集: {len(df_train)} bars, {df_train.index[0]} ~ {df_train.index[-1]}')
    print(f'测试集: {len(df_test)} bars, {df_test.index[0]} ~ {df_test.index[-1]}')
    print()

    # 计算指标（用全量数据，但只在测试集交易）
    vwap, upper, lower = calc_vwap(df, period=20)
    trend = get_daily_trend(df)

    # 生成信号
    signals = generate_signals(df, vwap, upper, lower, trend)

    # 回测测试集
    test_signals = signals.iloc[split_idx:]
    test_df = df.iloc[split_idx:]

    equity, trades = backtest(test_df, test_signals)

    # 统计
    wins = sum(1 for t in trades if t.get('pnl', 0) > 0)
    losses = sum(1 for t in trades if t.get('pnl', 0) < 0)
    total_trades = wins + losses

    print('=' * 50)
    print('  VWAP Bands + Multi-Timeframe OOS 回测')
    print('=' * 50)
    print()
    print(f'测试集收益: {(equity/10000 - 1)*100:.2f}%')
    print(f'交易次数: {total_trades}')
    print(f'胜率: {wins/total_trades*100:.1f}%' if total_trades > 0 else '胜率: N/A')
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
