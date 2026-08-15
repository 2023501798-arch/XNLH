"""
Test 8 Novel A-Share Alpha Factors on CSI 1000 Dataset (158k bars).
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
panel_df = store.load_cross_sectional_panel(universe="csi1000")
engine = AShareFactorEngine(panel_df)

NOVEL_FACTORS = [
    # 1. 下影线恐慌吸筹 (Lower Wick Panic Absorption)
    {
        "name": "Alpha_Lower_Wick_Absorption",
        "family": "Intraday Price Action",
        "hypothesis": "Large lower shadow relative to daily range indicates strong institutional dip buying.",
        "expression": {"op": "div", "args": [{"op": "sub", "args": [{"op": "min", "args": [{"feature": "open"}, {"feature": "close"}]}, {"feature": "low"}]}, {"op": "add", "args": [{"feature": "hl_ratio"}, 0.001]}]}
    },
    # 2. 隔夜跳空反转 (Overnight Gap Fade)
    {
        "name": "Alpha_Overnight_Gap_Fade",
        "family": "Overnight Anomaly",
        "hypothesis": "Retail overreaction at market open creates gap-fill mean reversion.",
        "expression": {"op": "neg", "args": [{"op": "div", "args": [{"op": "sub", "args": [{"feature": "open"}, {"op": "delay", "args": [{"feature": "close"}], "window": 1}]}, {"op": "delay", "args": [{"feature": "close"}], "window": 1}]}]}
    },
    # 3. 价格二阶导加速度拐点 (Price Acceleration Inflection)
    {
        "name": "Alpha_Price_Acceleration_Inflection",
        "family": "Kinematics & Momentum",
        "hypothesis": "Positive change in price acceleration precedes momentum liftoff.",
        "expression": {"op": "delta", "args": [{"op": "delta", "args": [{"feature": "close"}], "window": 3}], "window": 3}
    },
    # 4. 真实波幅收缩后上行放量 (ATR Compression + Volume Surge)
    {
        "name": "Alpha_ATR_Compression_Vol_Surge",
        "family": "Volatility Breakout",
        "hypothesis": "Volatility compression coupled with volume expansion indicates directional launchpad.",
        "expression": {"op": "mul", "args": [{"op": "div", "args": [1.0, {"op": "add", "args": [{"op": "rmean", "args": [{"feature": "hl_ratio"}], "window": 10}, 0.001]}]}, {"op": "zscore", "args": [{"feature": "volume"}], "window": 20}]}
    },
    # 5. VWAP 上升趋势斜率 (VWAP Trend Gradient)
    {
        "name": "Alpha_VWAP_Trend_Gradient",
        "family": "Institutional Cost Support",
        "hypothesis": "Steeply rising volume-weighted average price indicates continuous aggressive accumulation.",
        "expression": {"op": "div", "args": [{"op": "delta", "args": [{"feature": "vwap"}], "window": 5}, {"op": "delay", "args": [{"feature": "vwap"}], "window": 5}]}
    },
    # 6. 量价时序相关性负向拐点 (Price-Volume Decoupling)
    {
        "name": "Alpha_PV_Decoupling_Surge",
        "family": "Volume-Price Interaction",
        "hypothesis": "Sudden drop in price-volume correlation during uptrends flags institutional absorption.",
        "expression": {"op": "delta", "args": [{"op": "corr", "args": [{"feature": "close"}, {"feature": "volume"}], "window": 10}], "window": 5}
    },
    # 7. 60日超跌深度反弹潜力 (60-Day Max Drawdown Deep Value)
    {
        "name": "Alpha_Deep_Value_Oversold_60D",
        "family": "Long-Horizon Reversal",
        "hypothesis": "Stocks at the bottom of their 60-day price channel have asymmetric upside reward.",
        "expression": {"op": "sub", "args": [1.0, {"op": "ts_rank", "args": [{"feature": "close"}], "window": 60}]}
    }
]

print("=" * 110)
print(f"{'Alpha Name':38s} | {'Rank IC':8s} | {'ICIR':6s} | {'IC Win%':7s} | {'LS Ann%':8s} | {'Mono':5s} | {'Status'}")
print("=" * 110)

results = []
for alpha in NOVEL_FACTORS:
    name = alpha["name"]
    expr = alpha["expression"]
    res = engine.evaluate_factor(expr)
    
    if res.get("status") == "SUCCESS":
        is_cand = res["is_candidate"]
        mark = "🌟 CANDIDATE" if is_cand else "❌ REJECT"
        print(f"{name:38s} | {res['rank_ic']:+8.4f} | {res['rank_icir']:+6.2f} | {res['ic_win_rate']:6.1f}% | {res['long_short_spread_annual']:+7.1f}% | {res['monotonicity']:+5.2f} | {mark}")
        results.append({**alpha, **res})
    else:
        print(f"{name:38s} | EVALUATION FAILED: {res.get('error')}")

print("=" * 110)
