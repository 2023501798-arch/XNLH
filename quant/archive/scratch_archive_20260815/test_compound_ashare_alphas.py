"""
Test Compound Non-Linear A-Share Alpha Interactions.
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

COMPOUND_ALPHAS = [
    # 1. 缩量超跌反转 (Low Volume Reversal)
    {
        "name": "Alpha_Low_Volume_Reversal",
        "family": "Volume-Conditioned Reversal",
        "hypothesis": "Oversold stocks with declining volume indicate selling exhaustion and high probability of rebound.",
        "expression": {"op": "mul", "args": [{"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]}, {"op": "sub", "args": [1.0, {"op": "ts_rank", "args": [{"feature": "volume"}], "window": 10}]}]}
    },
    # 2. 价量背离超跌反转 (Price-Volume Divergence Reversal)
    {
        "name": "Alpha_Price_Vol_Corr_Reversal",
        "family": "Volume-Conditioned Reversal",
        "hypothesis": "Reversal strength amplified when short-term price-volume correlation is negative.",
        "expression": {"op": "mul", "args": [{"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]}, {"op": "neg", "args": [{"op": "corr", "args": [{"feature": "close"}, {"feature": "volume"}], "window": 10}]}]}
    },
    # 3. 低换手筑底反转 (Low Turnover Base Reversal)
    {
        "name": "Alpha_Low_Turnover_Base_Reversal",
        "family": "Retail Exhaustion",
        "hypothesis": "Price decline accompanied by extremely low turnover indicates absence of institutional selling.",
        "expression": {"op": "mul", "args": [{"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]}, {"op": "neg", "args": [{"op": "zscore", "args": [{"feature": "turnover"}], "window": 20}]}]}
    },
    # 4. 非流动性过度反应反弹 (Illiquidity Overreaction Reversal)
    {
        "name": "Alpha_Illiquid_Overreaction_Rebound",
        "family": "Microstructure Friction",
        "hypothesis": "High price impact stocks overreact downward and rebound aggressively.",
        "expression": {"op": "mul", "args": [{"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]}, {"op": "div", "args": [{"op": "abs", "args": [{"feature": "ret_1d"}]}, {"op": "add", "args": [{"feature": "turnover"}, 0.001]}]}]}
    },
    # 5. 双重量价均价偏离 (VWAP Dual Gap)
    {
        "name": "Alpha_VWAP_Dual_Gap_Rebound",
        "family": "Institutional Liquidity Imbalance",
        "hypothesis": "Deviation below VWAP multiplied by short-term price decline captures institutional buy-the-dip liquidity.",
        "expression": {"op": "mul", "args": [{"op": "sub", "args": [{"feature": "vwap"}, {"feature": "close"}]}, {"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]}]}
    },
    # 6. 下行加速度衰竭拐点 (Downside Acceleration Exhaustion)
    {
        "name": "Alpha_Downside_Accel_Exhaustion",
        "family": "Kinematics & Momentum",
        "hypothesis": "Decelerating downward price velocity marks inflection point of mean reversion.",
        "expression": {"op": "mul", "args": [{"op": "neg", "args": [{"feature": "ret_5d"}]}, {"op": "delta", "args": [{"feature": "ret_5d"}], "window": 5}]}
    },
    # 7. 真实波幅收缩后反转 (ATR Contraction Reversal)
    {
        "name": "Alpha_Range_Contraction_Reversal",
        "family": "Volatility Dynamics",
        "hypothesis": "Short-term range compression during downtrends filters out high-momentum crashes.",
        "expression": {"op": "div", "args": [{"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]}, {"op": "add", "args": [{"feature": "hl_ratio"}, 0.001]}]}
    },
    # 8. 3日短期动量衰减 (3-Day Micro Reversal)
    {
        "name": "Alpha_Micro_Reversal_3D",
        "family": "Short-term Reversal",
        "hypothesis": "3-day rolling price reversal captures retail T+1 over-chasing cycle.",
        "expression": {"op": "neg", "args": [{"op": "delta", "args": [{"feature": "close"}], "window": 3}]}
    }
]

print("=" * 110)
print(f"{'Alpha Name':38s} | {'Rank IC':8s} | {'ICIR':6s} | {'IC Win%':7s} | {'LS Ann%':8s} | {'Mono':5s} | {'Status'}")
print("=" * 110)

results = []
for alpha in COMPOUND_ALPHAS:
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
    print(f"  • {c['name']} (IC: {c['rank_ic']:+.4f}, ICIR: {c['rank_icir']:+.2f}, LS Spread: {c['long_short_spread_annual']:+.1f}%, Win: {c['ic_win_rate']:.1f}%)")
