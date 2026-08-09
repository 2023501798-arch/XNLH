"""
BTC Intraday 15m 执行层策略

定位：执行器，不是预测器
在 4H 方向允许的前提下，寻找更优入场点

用法:
    from strategies.btc_intraday import BTCIntradayStrategy
    strategy = BTCIntradayStrategy()
    signal = strategy.generate(df_15m, trend_4h='LONG')
"""

from .strategy import BTCIntradayStrategy

__all__ = ['BTCIntradayStrategy']
