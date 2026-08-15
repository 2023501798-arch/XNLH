"""
Test Candidate Alphas on CSI 1000 Small-Cap Cross-Sectional Panel (158,618 bars).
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
print(f"Loaded CSI 1000 Panel: {len(panel_df):,} rows across {panel_df['symbol'].nunique()} stocks.\n")

engine = AShareFactorEngine(panel_df)

ALPHAS_TO_TEST = [
    {
        "name": "Alpha_Reversal_5D",
        "expression": {"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]},
        "hypothesis": "Short-term retail overreaction mean reversion."
    },
    {
        "name": "Alpha_Range_Contraction_Reversal",
        "expression": {"op": "div", "args": [{"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]}, {"op": "add", "args": [{"feature": "hl_ratio"}, 0.001]}]},
        "hypothesis": "Range compression during downtrends filters falling knives."
    },
    {
        "name": "Alpha_Low_Volume_Reversal",
        "expression": {"op": "mul", "args": [{"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]}, {"op": "sub", "args": [1.0, {"op": "ts_rank", "args": [{"feature": "volume"}], "window": 10}]}]},
        "hypothesis": "Shrinking volume during pullback indicates selling exhaustion."
    },
    {
        "name": "Alpha_Range_Stability_20D",
        "expression": {"op": "neg", "args": [{"op": "rmean", "args": [{"feature": "hl_ratio"}], "window": 20}]},
        "hypothesis": "Low price amplitude stocks provide steady alpha and bear market defense."
    },
    {
        "name": "Alpha_Corr_Price_Vol_Reversal",
        "expression": {"op": "neg", "args": [{"op": "corr", "args": [{"feature": "close"}, {"feature": "volume"}], "window": 10}]},
        "hypothesis": "Negative price-volume correlation signals capitulation and sharp rebound."
    }
]

print("=" * 110)
print(f"{'Alpha Name':38s} | {'Rank IC':8s} | {'ICIR':6s} | {'IC Win%':7s} | {'LS Ann%':8s} | {'Mono':5s} | {'Status'}")
print("=" * 110)

eval_results = []
for alpha in ALPHAS_TO_TEST:
    name = alpha["name"]
    expr = alpha["expression"]
    res = engine.evaluate_factor(expr)
    if res.get("status") == "SUCCESS":
        is_cand = res["is_candidate"]
        mark = "🌟 CANDIDATE" if is_cand else "❌ REJECT"
        print(f"{name:38s} | {res['rank_ic']:+8.4f} | {res['rank_icir']:+6.2f} | {res['ic_win_rate']:6.1f}% | {res['long_short_spread_annual']:+7.1f}% | {res['monotonicity']:+5.2f} | {mark}")
        eval_results.append({**alpha, **res})

# Multi-factor Top 10% Backtest on CSI 1000
factor_series_dict = {}
for a in ALPHAS_TO_TEST[:4]:  # Top 4 orthogonal pillars
    raw_vals = engine.compute_factor_panel(a["expression"])
    aligned_df = pd.DataFrame({'ts': engine.df['ts'], 'symbol': engine.df['symbol'], 'val': raw_vals})
    direction = +1
    z_scores = aligned_df.groupby('ts')['val'].transform(lambda s: (s - s.mean()) / (s.std() + 1e-8)) * direction
    factor_series_dict[a["name"]] = z_scores

df_factors = pd.DataFrame(factor_series_dict)
df_backtest = engine.df[['symbol', 'ts', 'ret_1d_fwd']].copy()
df_backtest['composite_alpha'] = df_factors.mean(axis=1)
df_backtest = df_backtest.dropna(subset=['composite_alpha', 'ret_1d_fwd'])

daily_records = []
for ts, day_df in df_backtest.groupby('ts'):
    if len(day_df) >= 20:
        n_top = max(1, int(len(day_df) * 0.10))
        top_stocks = day_df.nlargest(n_top, 'composite_alpha')
        top_ret = top_stocks['ret_1d_fwd'].mean()
        bmk_ret = day_df['ret_1d_fwd'].mean()
        excess_ret = top_ret - bmk_ret
        daily_records.append({'ts': ts, 'top_ret': top_ret, 'bmk_ret': bmk_ret, 'excess_ret': excess_ret})

df_daily = pd.DataFrame(daily_records)
df_daily['year'] = df_daily['ts'].dt.year

ann_factor = 250
top_ann = df_daily['top_ret'].mean() * ann_factor
bmk_ann = df_daily['bmk_ret'].mean() * ann_factor
excess_ann = df_daily['excess_ret'].mean() * ann_factor
excess_vol = df_daily['excess_ret'].std() * np.sqrt(ann_factor)
ir = excess_ann / (excess_vol + 1e-8)
win_rate = (df_daily['excess_ret'] > 0).mean()

print("\n" + "=" * 90)
print(f"  【中证 1000 小盘股全周期回测结果 (200只标的 / 158,618 根 K 线)】")
print("=" * 90)
print(f"  • Top 10% 多头组合年化收益: {top_ann * 100:+.2f}% (基准: {bmk_ann * 100:+.2f}%)")
print(f"  • 纯 Alpha 年化超额收益  : {excess_ann * 100:+.2f}%")
print(f"  • 信息比率 (Information Ratio): {ir:.2f}")
print(f"  • 超额日胜率              : {win_rate * 100:.1f}%\n")

print("-" * 90)
print(f"{'年份 (Year)':12s} | {'Top 10% 收益':12s} | {'基准收益':10s} | {'超额收益 (Alpha)':16s} | {'超额胜率':10s} | {'超额 IR':8s}")
print("-" * 90)

for yr, yr_group in df_daily.groupby('year'):
    y_top = (1.0 + yr_group['top_ret']).prod() - 1.0
    y_bmk = (1.0 + yr_group['bmk_ret']).prod() - 1.0
    y_excess = (1.0 + yr_group['excess_ret']).prod() - 1.0
    y_win = (yr_group['excess_ret'] > 0).mean()
    y_ir = (yr_group['excess_ret'].mean() / (yr_group['excess_ret'].std() + 1e-8)) * np.sqrt(len(yr_group))
    print(f"{str(yr):12s} | {y_top*100:+10.2f}% | {y_bmk*100:+8.2f}% | {y_excess*100:+14.2f}% | {y_win*100:8.1f}% | {y_ir:8.2f}")

print("=" * 90)
