"""
Test Orthogonal Alpha Families: Low Volatility, Medium-Term Momentum, Turnover Stability, and Volume-Price Trend.
"""
import sys, os, time, json
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT / "quant") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "quant"))

from ashare.ashare_data_store import AShareDataStore
from ashare.ashare_factor_engine import AShareFactorEngine
from research.alpha_factory.expression_generator import expr_to_str

store = AShareDataStore()
panel_df = store.load_cross_sectional_panel(universe="csi300")
engine = AShareFactorEngine(panel_df)

ORTHOGONAL_ALPHAS = [
    # 1. Low Volatility (低波动率)
    {
        "name": "Alpha_Low_Volatility_20D",
        "family": "Low Volatility Anomaly",
        "hypothesis": "Low volatility stocks exhibit higher risk-adjusted return and strong downside protection.",
        "expression": {"op": "neg", "args": [{"op": "rstd", "args": [{"feature": "close"}], "window": 20}]}
    },
    # 2. 60-Day Medium-Term Momentum (中期动量)
    {
        "name": "Alpha_Momentum_60D",
        "family": "Medium-Term Momentum",
        "hypothesis": "Medium-term trend persistence driven by institutional fundamental reassessment.",
        "expression": {"op": "ts_rank", "args": [{"feature": "close"}], "window": 60}
    },
    # 3. 20-Day Range Stability (低振幅防御)
    {
        "name": "Alpha_Range_Stability_20D",
        "family": "Low Volatility Anomaly",
        "hypothesis": "Narrow true range indicates steady accumulation without erratic speculation.",
        "expression": {"op": "neg", "args": [{"op": "rmean", "args": [{"feature": "hl_ratio"}], "window": 20}]}
    },
    # 4. Turnover Stability (换手率稳定性)
    {
        "name": "Alpha_Turnover_Stability_20D",
        "family": "Liquidity Quality",
        "hypothesis": "Stable institutional turnover avoids violent pump-and-dump retail crashes.",
        "expression": {"op": "neg", "args": [{"op": "rstd", "args": [{"feature": "turnover"}], "window": 20}]}
    },
    # 5. Volume-Price Upward Trend Confirmation (量价齐升)
    {
        "name": "Alpha_Volume_Price_Trend_20D",
        "family": "Volume-Price Trend",
        "hypothesis": "Simultaneous high rank in both price momentum and volume confirms genuine institutional buying.",
        "expression": {"op": "mul", "args": [{"op": "ts_rank", "args": [{"feature": "close"}], "window": 20}, {"op": "ts_rank", "args": [{"feature": "volume"}], "window": 20}]}
    },
    # 6. High VWAP Retention (筹码锁定度)
    {
        "name": "Alpha_VWAP_Retention",
        "family": "VWAP & Cost Defense",
        "hypothesis": "Close price consistently staying above VWAP signals strong institutional price support.",
        "expression": {"op": "rmean", "args": [{"op": "sub", "args": [{"feature": "close"}, {"feature": "vwap"}]}], "window": 10}
    }
]

print("=" * 110)
print(f"{'Alpha Name':38s} | {'Rank IC':8s} | {'ICIR':6s} | {'IC Win%':7s} | {'LS Ann%':8s} | {'Mono':5s} | {'Status'}")
print("=" * 110)

results = []
for alpha in ORTHOGONAL_ALPHAS:
    name = alpha["name"]
    expr = alpha["expression"]
    res = engine.evaluate_factor(expr)
    
    if res.get("status") == "SUCCESS":
        is_cand = res["is_candidate"]
        mark = "🌟 CANDIDATE" if is_cand else "❌ REJECT"
        print(f"{name:38s} | {res['rank_ic']:+8.4f} | {res['rank_icir']:+6.2f} | {res['ic_win_rate']:6.1f}% | {res['long_short_spread_annual']:+7.1f}% | {res['monotonicity']:+5.2f} | {mark}")
        results.append({
            "name": name,
            "family": alpha["family"],
            "hypothesis": alpha["hypothesis"],
            "expression_str": expr_to_str(expr),
            "expression_obj": expr,
            **res
        })
    else:
        print(f"{name:38s} | EVALUATION FAILED: {res.get('error')}")

print("=" * 110)
