"""
Dynamic Grid Trading (DGT) 策略回测

基于论文：Dynamic Grid Trading Strategy: From Zero Expectation to Market Outperformance
"""

import sys
sys.path.insert(0, 'D:/XNLH/kelly')

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from query import load


class DynamicGridStrategy:
    """动态网格策略"""

    def __init__(self, grid_size=0.02, max_grids=10, pos_size=0.1):
        """
        Args:
            grid_size: 网格大小 (2%)
            max_grids: 最大网格数
            pos_size: 每格仓位 (10%)
        """
        self.grid_size = grid_size
        self.max_grids = max_grids
        self.pos_size = pos_size

    def generate_signals(self, df):
        """生成网格信号"""
        signals = pd.Series(0, index=df.index)
        prices = df['close'].values

        # 动态网格参数
        base_price = prices[0]
        grid_high = base_price * (1 + self.grid_size)
        grid_low = base_price * (1 - self.grid_size)

        position = 0  # 当前持仓
        last_grid_price = base_price

        for i in range(1, len(prices)):
            price = prices[i]

            # 价格上涨突破网格
            if price >= grid_high:
                # 卖出信号
                if position > 0:
                    signals.iloc[i] = -1
                    position -= 1
                # 重置网格
                base_price = price
                grid_high = base_price * (1 + self.grid_size)
                grid_low = base_price * (1 - self.grid_size)

            # 价格下跌突破网格
            elif price <= grid_low:
                # 买入信号
                if position < self.max_grids:
                    signals.iloc[i] = 1
                    position += 1
                # 重置网格
                base_price = price
                grid_high = base_price * (1 + self.grid_size)
                grid_low = base_price * (1 - self.grid_size)

        return signals


def backtest(df, signals, sl_pct=0.05, tp_pct=0.10, pos_size=0.1, leverage=2.0):
    """回测"""
    equity = 10000
    position = 0
    entry_price = 0
    trades = []

    for i in range(1, len(df)):
        price = df['close'].iloc[i]

        # 有持仓
        if position != 0:
            if position > 0:
                pnl_pct = (price - entry_price) / entry_price
            else:
                pnl_pct = (entry_price - price) / entry_price

            # 止损/止盈
            if pnl_pct <= -sl_pct or pnl_pct >= tp_pct:
                trade_pnl = pnl_pct * pos_size * abs(position) * leverage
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
    df = load('BTC-USDT-SWAP', '1H')
    print(f'数据: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}')

    # 创建策略
    strategy = DynamicGridStrategy(
        grid_size=0.02,  # 2% 网格
        max_grids=5,     # 最多 5 格
        pos_size=0.1,    # 每格 10%
    )

    # 生成信号
    signals = strategy.generate_signals(df)

    # 回测
    equity, trades = backtest(df, signals)

    # 统计
    wins = sum(1 for t in trades if t.get('pnl', 0) > 0)
    losses = sum(1 for t in trades if t.get('pnl', 0) < 0)
    total_trades = wins + losses

    print()
    print('=' * 50)
    print('  Dynamic Grid Trading Backtest')
    print('=' * 50)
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
