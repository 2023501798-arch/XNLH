"""
Portfolio Manager — Determines position weights.
================================================
Receives: AlphaSignals
Outputs: PortfolioTargets (symbol, direction, weight)
Does NOT know about money or orders.
"""
import sqlite3
import pandas as pd
import numpy as np
from typing import List, Dict

from trading.models import AlphaSignal, PortfolioTarget, Direction


class PortfolioManager:
    """
    Portfolio Manager v1 — IC-weighted allocation.
    """

    def __init__(self, db_path=None):
        if db_path is None:
            import os
            base = os.environ.get("XNLH_DATA_DIR", os.path.join(os.path.dirname(__file__), "..", "data"))
            db_path = os.path.join(base, "alpha_os.db")
        self.db_path = db_path
        self.ic_lookback = 168  # 7 days
        from trading.strategy_config import WEIGHTS
        self.FIXED_IC = WEIGHTS

    def allocate(self, signals: List[AlphaSignal], universe: List[str] = None) -> List[PortfolioTarget]:
        """
        Convert AlphaSignals to PortfolioTargets with weights.

        Returns: List of PortfolioTarget
        """
        if not signals:
            return []

        # If FIXED_IC is injected, use it; otherwise fallback to dynamic IC weights
        if hasattr(self, 'FIXED_IC') and self.FIXED_IC:
            weights = self.FIXED_IC
        else:
            weights = self._get_ic_weights(universe or [s.symbol for s in signals])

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

    def _get_ic_weights(self, symbols: List[str]) -> Dict[str, float]:
        """Calculate IC-weighted allocations."""
        conn = sqlite3.connect(self.db_path)
        try:
            ic_values = {}
            limit = self.ic_lookback + 48

            for symbol in symbols:
                data = pd.read_sql('''
                    SELECT oi.ts, oi.oi_value, p.close
                    FROM open_interest oi
                    JOIN ohlcv_1h p ON oi.ts = p.ts AND oi.symbol = p.symbol
                    WHERE oi.symbol=?
                    ORDER BY oi.ts DESC
                    LIMIT ?
                ''', conn, params=(symbol, limit))

                if len(data) < self.ic_lookback + 24:
                    ic_values[symbol] = 0.01
                    continue

                data['ts'] = pd.to_datetime(data['ts'])
                data = data.set_index('ts').sort_index()

                # Compute factor and past returns
                data['oi_chg'] = data['oi_value'].pct_change(24)
                data['past_ret'] = data['close'].pct_change(6)
                data = data.dropna()

                if len(data) < self.ic_lookback:
                    ic_values[symbol] = 0.01
                    continue

                # Rolling IC
                ic = data['oi_chg'].rolling(self.ic_lookback).corr(data['past_ret'])
                ic_values[symbol] = max(abs(ic.iloc[-1]), 0.01)

            # Normalize weights
            total = sum(ic_values.values())
            weights = {s: v / total for s, v in ic_values.items()}

            return weights
        finally:
            conn.close()

    def get_current_weights(self, symbols: List[str]) -> Dict[str, float]:
        """Get current weights for monitoring."""
        return self._get_ic_weights(symbols)
