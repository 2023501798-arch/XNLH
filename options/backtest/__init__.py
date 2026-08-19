"""
期权专用回测引擎
================
模块化设计，替代旧 options/backtest.py 单文件原型。

核心组件:
- OptionsBacktestEngine: 逐日事件驱动回测引擎
- OptionPosition / OptionLeg: 多腿组合头寸管理
- IVSurface: IV 曲面模拟
- BacktestStats: 统计报告

示例:
    from options.backtest import OptionsBacktestEngine
    from options.backtest.strategies import signal_long_call

    engine = OptionsBacktestEngine(initial_capital=10000)
    results = engine.run(price_df, signal_func=signal_long_call)
    results.print_report()
"""

from options.backtest.engine import OptionsBacktestEngine
from options.backtest.position import OptionLeg, OptionPosition
from options.backtest.iv_surface import IVSurface, IVMode
from options.backtest.stats import BacktestStats

__all__ = [
    'OptionsBacktestEngine',
    'OptionLeg',
    'OptionPosition',
    'IVSurface',
    'IVMode',
    'BacktestStats',
]
