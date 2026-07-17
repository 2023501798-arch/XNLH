"""
测试参数优化器

用 BTCTrendStrategy + BTC 4H 数据验证 GridOptimizer 能跑通。
小参数网格，快速验证。
"""

import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import logging
logging.basicConfig(level=logging.INFO, format='%(name)s: %(message)s')

from data.query import load
from backtest.optimizer import GridOptimizer
from strategies.btc_trend.strategy import BTCTrendStrategy

# 加载数据
print("Loading BTC 4H data...")
df = load('BTC', '4H')
print(f"Loaded {len(df)} bars: {df.index[0]} ~ {df.index[-1]}")

# 小参数网格，快速验证
param_grid = {
    'ma_fast': [15, 20, 25],
    'ma_slow': [80, 100, 120],
    'atr_mult': [2.5, 3.0, 3.5],
}

total = 1
for v in param_grid.values():
    total *= len(v)
print(f"\nParameter grid: {total} combinations")
print(f"Params: {param_grid}")

# 跑优化
optimizer = GridOptimizer(
    engine=None,       # 默认引擎
    is_bars=2160,      # 1年 IS
    oos_bars=1080,     # 6个月 OOS
    step=1080,         # 滑动步长
    min_trades=5,      # 最少交易数（降低，因为脚手架信号少）
)

print("\nRunning optimization...")
report = optimizer.optimize(df, BTCTrendStrategy, param_grid)

print(report.summary())
