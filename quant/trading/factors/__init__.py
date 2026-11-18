"""
Factors Package — 策略因子库
"""

from trading.factors.breakout import BreakoutFactor
from trading.factors.template_factor import TemplateMomentumFactor
from trading.factor_base import FactorRegistry

# 默认自动注册现役与样板量化因子
FactorRegistry.register(BreakoutFactor())
FactorRegistry.register(TemplateMomentumFactor())

__all__ = ['BreakoutFactor', 'TemplateMomentumFactor', 'FactorRegistry']
