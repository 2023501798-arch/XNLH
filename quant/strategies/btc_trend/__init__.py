"""
BTC Trend Strategy v1

基于 hardening.py 的加固版趋势策略。
- MA20/MA100 金叉入场
- Daily MA200 趋势过滤
- ATR 3x 跟踪止损
- 下一根 K 线开盘价成交
"""

from .strategy import BTCTrendStrategy

__all__ = ['BTCTrendStrategy']
