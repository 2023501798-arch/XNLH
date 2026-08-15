"""
Portfolio Manager — Determines position weights.
================================================
Receives: AlphaSignals
Outputs: PortfolioTargets (symbol, direction, weight)
Does NOT know about money or orders.

V2.0: dual_mode_1h 使用固定权重 (SYMBOL_CONFIG), 不再依赖 OI IC 计算。
"""
from typing import List, Dict

from trading.models import AlphaSignal, PortfolioTarget, Direction


class PortfolioManager:
    """
    Portfolio Manager v2 — Fixed-weight allocation for dual_mode_1h.
    """

    def __init__(self, db_path=None):
        from trading.strategy_config import WEIGHTS
        self.FIXED_IC = WEIGHTS

    def allocate(self, signals: List[AlphaSignal], universe: List[str] = None) -> List[PortfolioTarget]:
        """
        Convert AlphaSignals to PortfolioTargets with fixed weights.
        """
        if not signals:
            return []

        weights = self.FIXED_IC
        targets = []
        for signal in signals:
            weight = weights.get(signal.symbol, 1.0 / len(signals))
            target = PortfolioTarget(
                symbol=signal.symbol,
                direction=signal.direction,
                weight=weight,
                score=signal.score,
                confidence=signal.confidence,
                alpha_name=signal.alpha_name,
            )
            targets.append(target)

        return targets

    def get_current_weights(self, symbols: List[str]) -> Dict[str, float]:
        """Get current weights for monitoring."""
        return self.FIXED_IC
