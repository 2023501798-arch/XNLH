"""
A-Share Cross-Sectional Factor Engine
=====================================
Calculates Rank IC, Rank ICIR, Quantile Spreads (Q1-Q5), Monotonicity, and Turnover
on A-Share cross-sectional panels.
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats
from typing import Dict, Any, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT / "quant") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "quant"))

from research.alpha_factory.operator_library import OPERATORS


class AShareFactorEngine:
    """Evaluates Alpha factor expressions on cross-sectional A-Share panels."""

    def __init__(self, panel_df: pd.DataFrame):
        """
        panel_df must contain: ['symbol', 'ts', 'open', 'high', 'low', 'close', 'volume', 'amount', 'turnover']
        sorted by ts ASC, symbol ASC.
        """
        self.df = panel_df.copy().sort_values(['ts', 'symbol']).reset_index(drop=True)
        self._prepare_base_features()

    def _prepare_base_features(self):
        """Precompute base and derived features for all stocks."""
        # 1. Forward returns
        self.df['ret_1d_fwd'] = self.df.groupby('symbol')['close'].shift(-1) / self.df['close'] - 1.0
        self.df['ret_5d_fwd'] = self.df.groupby('symbol')['close'].shift(-5) / self.df['close'] - 1.0

        # 2. Historical returns
        for w in [1, 3, 5, 10, 20, 60]:
            self.df[f'ret_{w}d'] = self.df.groupby('symbol')['close'].pct_change(w)
            self.df[f'vol_{w}d'] = self.df.groupby('symbol')['volume'].pct_change(w)

        # 3. Liquidity & Volatility proxies
        self.df['vwap'] = self.df['amount'] / (self.df['volume'] * 100 + 1e-5)
        self.df['hl_ratio'] = (self.df['high'] - self.df['low']) / (self.df['close'] + 1e-5)
        self.df['close_vol_ratio'] = self.df['ret_1d'] / (self.df['turnover'] + 1e-5)

    def evaluate_expression_on_stock(self, expr: Any, stock_df: pd.DataFrame) -> pd.Series:
        """Recursively compute factor values on a single stock's time-series."""
        if isinstance(expr, str):
            feat = expr
            if feat in stock_df.columns:
                return stock_df[feat]
            elif feat == 'vol':
                return stock_df['volume']
            elif feat == 'ret':
                return stock_df.get('ret_1d', stock_df['close'].pct_change(1))
            else:
                return stock_df['close']

        if isinstance(expr, (int, float)):
            return expr

        if not isinstance(expr, dict):
            return stock_df['close']

        if 'feature' in expr:
            feat = expr['feature']
            if feat in stock_df.columns:
                return stock_df[feat]
            elif feat == 'vol':
                return stock_df['volume']
            elif feat == 'ret':
                return stock_df.get('ret_1d', stock_df['close'].pct_change(1))
            else:
                return stock_df['close']

        op_name = expr.get('op', 'add')
        args = expr.get('args', [])
        window = expr.get('window')

        if op_name not in OPERATORS:
            raise ValueError(f"Unknown operator: {op_name}")

        op = OPERATORS[op_name]
        fn = op['fn']

        # Extract window if passed as the second argument in binary/windowed operator
        if op.get('has_window') and window is None and len(args) == 2 and isinstance(args[1], (int, float)):
            window = int(args[1])
            args = [args[0]]
        elif op.get('has_window') and window is None and len(args) == 3 and isinstance(args[2], (int, float)):
            window = int(args[2])
            args = [args[0], args[1]]

        evaluated_args = [self.evaluate_expression_on_stock(a, stock_df) for a in args]

        if window is not None:
            return fn(*evaluated_args, int(window))
        else:
            return fn(*evaluated_args)

    def compute_factor_panel(self, expr: Dict) -> pd.Series:
        """Compute the factor values across the entire panel (per symbol, then merged)."""
        factor_series_list = []
        for sym, group in self.df.groupby('symbol', sort=False):
            res = self.evaluate_expression_on_stock(expr, group)
            factor_series_list.append(res)
        
        factor_raw = pd.concat(factor_series_list).sort_index()
        return factor_raw

    def evaluate_factor(self, expr: Dict, fwd_horizon: str = 'ret_1d_fwd') -> Dict[str, Any]:
        """
        Evaluate full cross-sectional performance metrics of the factor expression.
        Returns: Rank IC, ICIR, IC Win Rate, Q1-Q5 Monotonicity, Long-Short Return, etc.
        """
        try:
            factor_vals = self.compute_factor_panel(expr)
        except Exception as e:
            return {"status": "ERROR", "error": str(e)}

        temp_df = self.df[['symbol', 'ts', fwd_horizon]].copy()
        temp_df['factor'] = factor_vals
        temp_df = temp_df.dropna(subset=['factor', fwd_horizon])

        if len(temp_df) < 500:
            return {"status": "INSUFFICIENT_DATA", "n_records": len(temp_df)}

        # 1. Daily Cross-Sectional Rank IC (Spearman)
        daily_ics = []
        for ts, day_group in temp_df.groupby('ts'):
            if len(day_group) >= 10:
                corr, _ = stats.spearmanr(day_group['factor'], day_group[fwd_horizon])
                if not np.isnan(corr):
                    daily_ics.append(corr)

        if not daily_ics:
            return {"status": "NO_VALID_IC"}

        daily_ics = np.array(daily_ics)
        mean_ic = float(np.mean(daily_ics))
        std_ic = float(np.std(daily_ics))
        icir = float((mean_ic / (std_ic + 1e-8)) * np.sqrt(250))
        ic_win_rate = float(np.mean(daily_ics > 0)) if mean_ic >= 0 else float(np.mean(daily_ics < 0))

        # 2. Quintile Sorting (Q1 = Lowest Factor Score, Q5 = Highest Factor Score)
        # Using labels=False with duplicates='drop' to avoid label length mismatch
        try:
            temp_df['quintile'] = temp_df.groupby('ts')['factor'].transform(
                lambda x: pd.qcut(x.rank(method='first'), 5, labels=False, duplicates='drop') + 1 if len(x) >= 5 else np.nan
            )
            q_returns = temp_df.groupby('quintile', observed=False)[fwd_horizon].mean()
            q_annual = q_returns * 250
            valid_q = q_returns.dropna()
        except Exception:
            valid_q = pd.Series()
            q_annual = pd.Series()

        # Monotonicity check (Correlation between Quintile Index and Mean Return)
        if len(valid_q) >= 4:
            mono_corr, _ = stats.spearmanr(list(range(1, len(valid_q) + 1)), valid_q.values)
            long_short_spread = float(valid_q.iloc[-1] - valid_q.iloc[0]) * 250
        else:
            mono_corr = 0.0
            long_short_spread = 0.0

        # Pass criteria: |Rank IC| >= 0.03 and |ICIR| >= 0.5 and IC Win Rate >= 55%
        is_candidate = bool(abs(mean_ic) >= 0.03 and abs(icir) >= 0.50 and ic_win_rate >= 0.55)

        return {
            "status": "SUCCESS",
            "rank_ic": round(mean_ic, 4),
            "rank_icir": round(icir, 2),
            "ic_win_rate": round(ic_win_rate * 100, 1),
            "ic_days": len(daily_ics),
            "monotonicity": round(float(mono_corr), 2),
            "long_short_spread_annual": round(long_short_spread * 100, 2),
            "q_returns_annual": {f"Q{i}": round(float(v) * 100, 2) for i, v in enumerate(valid_q.values, 1)},
            "is_candidate": is_candidate
        }
