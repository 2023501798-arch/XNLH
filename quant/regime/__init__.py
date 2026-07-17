"""
Market Regime Layer v2 — 正交特征系统

四个独立维度:
1. Trend Structure (MA50/200 斜率/曲率)
2. Volatility State (ATR 百分位/vol z-score)
3. Market Efficiency (Hurst/自相关)
4. Flow/Participation (成交量/区间扩张)

用法:
    from regime.market_regime import RegimeDetectorV2, MarketRegime
    from regime.validation import RegimeValidator, run_validation
"""

from .market_regime import RegimeDetectorV2, MarketRegime
from .validation import RegimeValidator, run_validation

__all__ = ['RegimeDetectorV2', 'MarketRegime', 'RegimeValidator', 'run_validation']
