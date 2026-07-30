"""
XNLH AlphaOS Vectorized Backtest Engine (极速向量化回测引擎)
=============================================================
High-performance NumPy vectorized backtester for fast multi-parameter scans.
Inspired by Obsidian Quant Knowledge Base: '加密货币量化回测优化深度研究.md'.
"""
import sys
import os
import sqlite3
import pandas as pd
import numpy as np
import time

class VectorizedEngine:
    """向量化极速回测引擎"""
    def __init__(self, fee=0.0005, slippage=0.0001, pos_size=0.33, initial_capital=547.0):
        self.fee = fee
        self.slippage = slippage
        self.pos_size = pos_size
        self.initial_capital = initial_capital

    def run_fast(self, df_factor, df_price, lookback=24, threshold=20):
        """
        基于 NumPy 矩阵运算的极速回测逻辑 (Vectorized)
        """
        # 1. 计算信号 (Vectorized Rolling Percentiles)
        factor = df_factor['factor'].values
        n = len(factor)
        signals = np.zeros(n, dtype=int)

        if n <= lookback:
            return {'trades': 0, 'win_rate': 0.0, 'exp': 0.0, 'pf': 0.0, 'equity': self.initial_capital}

        # 向量化滚动分位数计算
        for i in range(lookback, n):
            window = factor[i-lookback:i]
            p_high = np.percentile(window, 100 - threshold)
            p_low = np.percentile(window, threshold)
            if factor[i] >= p_high:
                signals[i] = 1
            elif factor[i] <= p_low:
                signals[i] = -1

        # 2. 向量化持仓与收益计算
        # 信号滞后 1 期执行
        pos = np.roll(signals, 1)
        pos[0] = 0

        close_prices = df_price['close'].values
        price_returns = np.zeros(n)
        price_returns[1:] = (close_prices[1:] - close_prices[:-1]) / close_prices[:-1]

        # 减去交易摩擦 (手续费 + 滑点)
        trade_entry = (pos != 0) & (np.roll(pos, 1) == 0)
        trade_exit = (pos == 0) & (np.roll(pos, 1) != 0)
        friction = (trade_entry | trade_exit) * (self.fee + self.slippage)

        strategy_returns = (pos * price_returns * self.pos_size) - friction

        # 3. 统计指标计算
        trade_returns = strategy_returns[pos != 0]
        n_trades = len(np.where(trade_entry)[0])

        if n_trades == 0 or len(trade_returns) == 0:
            return {'trades': 0, 'win_rate': 0.0, 'exp': 0.0, 'pf': 0.0, 'equity': self.initial_capital}

        wins = trade_returns[trade_returns > 0]
        losses = trade_returns[trade_returns < 0]

        win_rate = (len(wins) / len(trade_returns)) * 100 if len(trade_returns) > 0 else 0.0
        exp = np.mean(trade_returns) * 100
        gross_profit = np.sum(wins)
        gross_loss = np.abs(np.sum(losses))
        pf = (gross_profit / gross_loss) if gross_loss > 0 else np.nan

        cum_returns = np.cumprod(1 + strategy_returns)
        final_equity = self.initial_capital * cum_returns[-1]

        return {
            'trades': n_trades,
            'win_rate': win_rate,
            'exp': exp,
            'pf': pf,
            'equity': final_equity
        }

def run_vectorized_scan_demo():
    print("=" * 80)
    print("       【XNLH 极速向量化回测引擎 (Vectorized Backtest Engine)】")
    print("=" * 80)

    os_db_path = 'd:/XNLH/data/alpha_os.db'
    if not os.path.exists(os_db_path):
        os_db_path = '/opt/xnlh/data/alpha_os.db'

    if not os.path.exists(os_db_path):
        print(f"[ERROR] Database not found: {os_db_path}")
        return

    conn = sqlite3.connect(os_db_path)
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol="BTC" ORDER BY ts', conn)
    price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol="BTC" ORDER BY ts', conn)
    conn.close()

    oi['ts'] = pd.to_datetime(oi['ts'], format='mixed')
    price['ts'] = pd.to_datetime(price['ts'], format='mixed')
    merged = oi.set_index('ts').join(price.set_index('ts'), how='inner').dropna()
    df_6h = merged.resample('6h').agg({
        'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'
    }).dropna()
    df_6h['factor'] = df_6h['oi_value'].pct_change(1)

    engine = VectorizedEngine()

    print("\n>>> 开始进行 42 组参数组合网格全空间极速扫描...")
    start_t = time.time()

    lookbacks = [18, 20, 22, 24, 26, 28, 30]
    thresholds = [12, 15, 18, 20, 22, 25]

    results = []
    for lb in lookbacks:
        for th in thresholds:
            res = engine.run_fast(df_6h[['factor']], df_6h[['close']], lookback=lb, threshold=th)
            results.append((lb, th, res['trades'], res['win_rate'], res['exp'], res['pf']))

    elapsed = time.time() - start_t
    print(f"  - 42 组全空间向量化扫描完成! 耗时仅: {elapsed*1000:.2f} ms ({elapsed:.4f} 秒)")
    print(f"  - 平均单组参数回测时间: {(elapsed*1000)/42:.3f} ms")

    print("\n>>> 向量化扫描结果示例 (Top 5 Sharpe/PF 组合):")
    df_res = pd.DataFrame(results, columns=['Lookback', 'Threshold', 'Trades', 'WinRate%', 'Exp%', 'PF'])
    df_res = df_res.sort_values('PF', ascending=False).reset_index(drop=True)
    print(df_res.head(5).to_string())

if __name__ == '__main__':
    run_vectorized_scan_demo()
