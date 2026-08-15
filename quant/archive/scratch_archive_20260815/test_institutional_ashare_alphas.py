"""
Institutional A-Share Alpha Benchmarking Suite (GTJA 191 & Institutional Quant Literature).
Evaluates 15 battle-tested quantitative Alpha formulas specifically adapted for Chinese A-shares.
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

print(f"Panel loaded: {len(panel_df)} rows across {panel_df['symbol'].nunique()} stocks.\n")

INSTITUTIONAL_ALPHAS = [
    # 1. 5-Day Reversal
    {
        "name": "Alpha_Reversal_5D",
        "family": "Short-term Reversal",
        "hypothesis": "A-share retail overreaction causes mean reversion over 5-day horizon.",
        "expression": {"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]}
    },
    # 2. 1-Day Reversal (Yesterday's Return Inversion)
    {
        "name": "Alpha_Reversal_1D",
        "family": "Short-term Reversal",
        "hypothesis": "Daily T+1 institutional liquidity provision creates 1-day mean reversion.",
        "expression": {"op": "neg", "args": [{"feature": "ret_1d"}]}
    },
    # 3. GTJA #1: Volume-Price Rank Inversion
    {
        "name": "Alpha_GTJA_001_Vol_Price_Rank",
        "family": "Volume-Price Divergence",
        "hypothesis": "Negative rank correlation between short-term price and volume indicates trend exhaustion.",
        "expression": {"op": "mul", "args": [{"op": "neg", "args": [{"op": "ts_rank", "args": [{"feature": "close"}], "window": 5}]}, {"op": "ts_rank", "args": [{"feature": "volume"}], "window": 5}]}
    },
    # 4. GTJA #17: VWAP-Price Gap
    {
        "name": "Alpha_GTJA_017_VWAP_Gap",
        "family": "Liquidity & VWAP",
        "hypothesis": "Deviation between close price and daily volume-weighted average price (VWAP) captures intraday institutional flow imbalance.",
        "expression": {"op": "sub", "args": [{"feature": "vwap"}, {"feature": "close"}]}
    },
    # 5. GTJA #38: High Turnover Decay Reversal
    {
        "name": "Alpha_GTJA_038_Turnover_Decay_Reversal",
        "family": "Retail Crowding Reversal",
        "hypothesis": "Excess return relative to 20-day moving average weighted by turnover Z-score captures retail buying exhaustion.",
        "expression": {"op": "mul", "args": [{"op": "sub", "args": [{"feature": "ret_5d"}, {"op": "rmean", "args": [{"feature": "ret_5d"}], "window": 20}]}, {"op": "zscore", "args": [{"feature": "turnover"}], "window": 20}]}
    },
    # 6. Retail Crowding Surge (Turnover Fast vs Slow ZScore)
    {
        "name": "Alpha_Retail_Crowding_Surge",
        "family": "Retail Crowding Reversal",
        "hypothesis": "Sharp spike in 5-day turnover relative to 60-day baseline signals unsustainable speculative frenzy.",
        "expression": {"op": "neg", "args": [{"op": "sub", "args": [{"op": "rmean", "args": [{"feature": "turnover"}], "window": 5}, {"op": "rmean", "args": [{"feature": "turnover"}], "window": 60}]}]}
    },
    # 7. Amihud Illiquidity Volatility Interaction
    {
        "name": "Alpha_Amihud_Vol_Interaction",
        "family": "Illiquidity & Volatility",
        "hypothesis": "Illiquid stocks experiencing volatility contraction generate asymmetric upside breakout.",
        "expression": {"op": "mul", "args": [{"op": "div", "args": [{"op": "abs", "args": [{"feature": "ret_1d"}]}, {"feature": "turnover"}]}, {"op": "sub", "args": [{"op": "rstd", "args": [{"feature": "close"}], "window": 20}, {"op": "rstd", "args": [{"feature": "close"}], "window": 5}]}]}
    },
    # 8. Range Wick Pressure (Upper Shadow Resistance)
    {
        "name": "Alpha_Upper_Wick_Trapped_Longs",
        "family": "Intraday Trapped Capital",
        "hypothesis": "Large upper shadow (high minus max of open/close) represents trapped long retail capital creating selling pressure.",
        "expression": {"op": "neg", "args": [{"op": "div", "args": [{"op": "sub", "args": [{"feature": "high"}, {"feature": "close"}]}, {"op": "add", "args": [{"feature": "hl_ratio"}, 0.001]}]}]}
    },
    # 9. Low Price-Volume Correlation Momentum Inversion
    {
        "name": "Alpha_Corr_Price_Vol_Reversal",
        "family": "Volume-Price Divergence",
        "hypothesis": "Strong positive price-volume correlation in A-shares often marks the blow-off top of a rally.",
        "expression": {"op": "neg", "args": [{"op": "corr", "args": [{"feature": "close"}, {"feature": "volume"}], "window": 10}]}
    },
    # 10. Multi-Timeframe Momentum Decay
    {
        "name": "Alpha_MTF_Momentum_Decay",
        "family": "Momentum Acceleration",
        "hypothesis": "Loss of short-term momentum relative to medium-term trend predicts trend reversal.",
        "expression": {"op": "sub", "args": [{"op": "ts_rank", "args": [{"feature": "ret_5d"}], "window": 10}, {"op": "ts_rank", "args": [{"feature": "ret_20d"}], "window": 20}]}
    },
    # 11. Volatility Asymmetry / Range Ratio
    {
        "name": "Alpha_Volatility_Compression_Breakout",
        "family": "Volatility Dynamics",
        "hypothesis": "5-day range compression relative to 20-day volatility indicates imminent directional expansion.",
        "expression": {"op": "div", "args": [{"op": "rmean", "args": [{"feature": "hl_ratio"}], "window": 5}, {"op": "rstd", "args": [{"feature": "close"}], "window": 20}]}
    },
    # 12. Volume Surge with Price Lag
    {
        "name": "Alpha_Volume_Surge_Price_Lag",
        "family": "Volume-Price Divergence",
        "hypothesis": "Volume surging (institutional accumulation) while price remains subdued predicts upcoming rally.",
        "expression": {"op": "sub", "args": [{"op": "zscore", "args": [{"feature": "volume"}], "window": 20}, {"op": "zscore", "args": [{"feature": "close"}], "window": 20}]}
    }
]

results = []
print("=" * 110)
print(f"{'Alpha Name':38s} | {'Rank IC':8s} | {'ICIR':6s} | {'IC Win%':7s} | {'LS Ann%':8s} | {'Mono':5s} | {'Status'}")
print("=" * 110)

for alpha in INSTITUTIONAL_ALPHAS:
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
candidates = [r for r in results if r["is_candidate"]]
print(f"\nTotal Tested: {len(results)} | Verified Candidates (Rank IC >= 0.03 & ICIR >= 0.50): {len(candidates)}")
for c in candidates:
    print(f"  • {c['name']} (IC: {c['rank_ic']:+.4f}, ICIR: {c['rank_icir']:+.2f}, LS Spread: {c['long_short_spread_annual']:+.1f}%)")
