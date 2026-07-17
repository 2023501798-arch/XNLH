"""
策略层

所有策略必须继承 BaseStrategy，实现 generate() 方法。
策略只负责：输入 OHLCV -> 输出 Signal。
不关心杠杆、下单、资金。
"""

from .base import BaseStrategy, Signal

__all__ = ['BaseStrategy', 'Signal']
