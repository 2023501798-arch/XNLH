"""
Factors Package — 策略因子库
"""

from trading.factors.dual_mode import DualModeFactor
from trading.factors.template_factor import TemplateMomentumFactor
from trading.factor_base import FactorRegistry

# 默认自动注册现役与样板量化因子
FactorRegistry.register(DualModeFactor())
FactorRegistry.register(TemplateMomentumFactor())

__all__ = ['DualModeFactor', 'TemplateMomentumFactor', 'FactorRegistry']
