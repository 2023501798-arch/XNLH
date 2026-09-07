"""
Factors Package — 策略因子库
"""

from trading.factors.dual_mode import DualModeFactor
from trading.factor_base import FactorRegistry

# 默认自动注册现役量化因子
FactorRegistry.register(DualModeFactor())

__all__ = ['DualModeFactor', 'FactorRegistry']
