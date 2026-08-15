"""
Run a multi-batch Alpha-GPT factor mining session and print all factor evaluations.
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
from ashare.ashare_alpha_gpt import AShareAlphaGPT
from research.alpha_factory.expression_generator import expr_to_str

store = AShareDataStore()
panel_df = store.load_cross_sectional_panel(universe="csi300")
engine = AShareFactorEngine(panel_df)
gpt = AShareAlphaGPT()

print(f"Loaded panel: {len(panel_df)} rows across {panel_df['symbol'].nunique()} stocks.\n")

themes = [
    "Reversal on High Turnover & Volume Exhaustion",
    "Amihud Illiquidity Premium & Volatility Squeeze",
    "Price-Volume Divergence & Range Wick Resistance",
    "Multi-timeframe Momentum Decay & Volume Surge"
]

all_factors = []
for i, theme in enumerate(themes, 1):
    print(f"=== [Batch {i}/4] Generating: {theme} ===")
    alphas = gpt.generate_alpha_batch(count=3, theme=theme)
    print(f"Parsed {len(alphas)} factors from LLM.")
    
    for a in alphas:
        name = a.get("name", "Unknown")
        hypo = a.get("hypothesis", "")
        expr = a.get("expression", {})
        
        res = engine.evaluate_factor(expr)
        expr_s = expr_to_str(expr)
        
        if res.get("status") == "SUCCESS":
            mark = "🌟 CANDIDATE" if res["is_candidate"] else "❌ REJECT"
            print(f"  [{name:35s}] IC={res['rank_ic']:+.4f} | ICIR={res['rank_icir']:+5.2f} | Win={res['ic_win_rate']:.1f}% | LS={res['long_short_spread_annual']:+5.1f}% => {mark}")
            all_factors.append({
                "name": name,
                "theme": theme,
                "hypothesis": hypo,
                "expression_str": expr_s,
                "expression_obj": expr,
                **res
            })
        else:
            print(f"  [{name:35s}] Failed: {res.get('error')}")

print("\n" + "=" * 80)
print(f"Total Evaluated: {len(all_factors)} | Candidates: {sum(1 for f in all_factors if f['is_candidate'])}")
