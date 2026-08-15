"""
Comprehensive A-Share Multi-Factor Composite Strategy Backtest & Correlation Analysis.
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

SELECTED_ALPHAS = [
    {
        "name": "Alpha_Reversal_5D",
        "direction": +1,
        "expression": {"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]},
        "hypothesis": "Short-term price reversal due to retail overreaction."
    },
    {
        "name": "Alpha_Range_Contraction_Reversal",
        "direction": +1,
        "expression": {"op": "div", "args": [{"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]}, {"op": "add", "args": [{"feature": "hl_ratio"}, 0.001]}]},
        "hypothesis": "Range compression during downtrends filters out falling knife crashes."
    },
    {
        "name": "Alpha_VWAP_Dual_Gap_Rebound",
        "direction": -1,  # Negative IC means lower value -> higher future return, so invert
        "expression": {"op": "mul", "args": [{"op": "sub", "args": [{"feature": "vwap"}, {"feature": "close"}]}, {"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]}]},
        "hypothesis": "Price below VWAP during selloff captures institutional accumulation liquidity."
    },
    {
        "name": "Alpha_Low_Volume_Reversal",
        "direction": +1,
        "expression": {"op": "mul", "args": [{"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]}, {"op": "sub", "args": [1.0, {"op": "ts_rank", "args": [{"feature": "volume"}], "window": 10}]}]},
        "hypothesis": "Shrinking volume during pullback indicates selling exhaustion."
    },
    {
        "name": "Alpha_Illiquid_Overreaction_Rebound",
        "direction": +1,
        "expression": {"op": "mul", "args": [{"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]}, {"op": "div", "args": [{"op": "abs", "args": [{"feature": "ret_1d"}]}, {"op": "add", "args": [{"feature": "turnover"}, 0.001]}]}]},
        "hypothesis": "Illiquid stocks overreact downward and rebound aggressively."
    }
]

print("=" * 90)
print("  【A 股多因子组合回测系统 (A-Share Multi-Factor Strategy Engine)】")
print("=" * 90)

# 1. Compute Factor Series
factor_series_dict = {}
for a in SELECTED_ALPHAS:
    raw_vals = engine.compute_factor_panel(a["expression"])
    # Cross-sectional Z-score standardization per day
    aligned_df = pd.DataFrame({'ts': engine.df['ts'], 'symbol': engine.df['symbol'], 'val': raw_vals})
    z_scores = aligned_df.groupby('ts')['val'].transform(lambda s: (s - s.mean()) / (s.std() + 1e-8)) * a["direction"]
    factor_series_dict[a["name"]] = z_scores

df_factors = pd.DataFrame(factor_series_dict)

# 2. Correlation Matrix
print("\n[Phase 1] 因子相关性矩阵 (Cross-Sectional Correlation Matrix):")
corr_matrix = df_factors.corr()
print(corr_matrix.round(3).to_string())

# 3. Composite Score
df_backtest = engine.df[['symbol', 'ts', 'ret_1d_fwd']].copy()
df_backtest['composite_alpha'] = df_factors.mean(axis=1)
df_backtest = df_backtest.dropna(subset=['composite_alpha', 'ret_1d_fwd'])

# 4. Daily Portfolio Simulation (Top 10% vs Benchmark)
daily_records = []
for ts, day_df in df_backtest.groupby('ts'):
    if len(day_df) >= 10:
        n_top = max(1, int(len(day_df) * 0.10))
        top_stocks = day_df.nlargest(n_top, 'composite_alpha')
        
        top_ret = top_stocks['ret_1d_fwd'].mean()
        bmk_ret = day_df['ret_1d_fwd'].mean()
        excess_ret = top_ret - bmk_ret
        
        daily_records.append({
            'ts': ts,
            'top_ret': top_ret,
            'bmk_ret': bmk_ret,
            'excess_ret': excess_ret
        })

df_daily = pd.DataFrame(daily_records)
df_daily['year'] = df_daily['ts'].dt.year

# 5. Overall Performance Metrics
n_days = len(df_daily)
ann_factor = 250

top_ann_ret = df_daily['top_ret'].mean() * ann_factor
bmk_ann_ret = df_daily['bmk_ret'].mean() * ann_factor
excess_ann_ret = df_daily['excess_ret'].mean() * ann_factor
excess_vol = df_daily['excess_ret'].std() * np.sqrt(ann_factor)
top_vol = df_daily['top_ret'].std() * np.sqrt(ann_factor)
sharpe = (top_ann_ret - 0.02) / (top_vol + 1e-8)
ir = excess_ann_ret / (excess_vol + 1e-8)

# Cumulative Curves & Max Drawdowns
df_daily['cum_top'] = (1.0 + df_daily['top_ret']).cumprod()
df_daily['cum_bmk'] = (1.0 + df_daily['bmk_ret']).cumprod()
df_daily['cum_excess'] = (1.0 + df_daily['excess_ret']).cumprod()

peak_top = df_daily['cum_top'].cummax()
dd_top = (df_daily['cum_top'] - peak_top) / peak_top
max_dd_top = dd_top.min()

peak_excess = df_daily['cum_excess'].cummax()
dd_excess = (df_daily['cum_excess'] - peak_excess) / peak_excess
max_dd_excess = dd_excess.min()

excess_win_rate = (df_daily['excess_ret'] > 0).mean()

print("\n" + "=" * 90)
print(f"  【全周期回测指标 (2023-01 至 2026-08，共 {n_days} 个交易日)】")
print("=" * 90)
print(f"  • Top 10% 多头组合年化收益 : {top_ann_ret * 100:+.2f}%")
print(f"  • CSI 300 基准年化收益     : {bmk_ann_ret * 100:+.2f}%")
print(f"  • 纯 Alpha 年化超额收益   : {excess_ann_ret * 100:+.2f}%")
print(f"  • 信息比率 (Information Ratio): {ir:.2f}")
print(f"  • 夏普比率 (Sharpe Ratio)     : {sharpe:.2f}")
print(f"  • 超额收益胜率 (Excess Win%): {excess_win_rate * 100:.1f}%")
print(f"  • 多头最大回撤 (Max DD)       : {max_dd_top * 100:.2f}%")
print(f"  • 超额最大回撤 (Excess Max DD): {max_dd_excess * 100:.2f}%\n")

# 6. Calendar Year Breakdown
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

# 7. Export summary metrics to JSON for the final report
summary_data = {
    "total_days": n_days,
    "top_ann_return": round(top_ann_ret * 100, 2),
    "bmk_ann_return": round(bmk_ann_ret * 100, 2),
    "excess_ann_return": round(excess_ann_ret * 100, 2),
    "information_ratio": round(ir, 2),
    "sharpe_ratio": round(sharpe, 2),
    "excess_win_rate": round(excess_win_rate * 100, 1),
    "max_drawdown_top": round(max_dd_top * 100, 2),
    "max_drawdown_excess": round(max_dd_excess * 100, 2),
    "corr_matrix": corr_matrix.round(3).to_dict(),
    "yearly": []
}

for yr, yr_group in df_daily.groupby('year'):
    y_top = (1.0 + yr_group['top_ret']).prod() - 1.0
    y_bmk = (1.0 + yr_group['bmk_ret']).prod() - 1.0
    y_excess = (1.0 + yr_group['excess_ret']).prod() - 1.0
    y_win = (yr_group['excess_ret'] > 0).mean()
    y_ir = (yr_group['excess_ret'].mean() / (yr_group['excess_ret'].std() + 1e-8)) * np.sqrt(len(yr_group))
    summary_data["yearly"].append({
        "year": int(yr),
        "top_ret": round(y_top * 100, 2),
        "bmk_ret": round(y_bmk * 100, 2),
        "excess_ret": round(y_excess * 100, 2),
        "win_rate": round(y_win * 100, 1),
        "ir": round(y_ir, 2)
    })

with open(PROJECT_ROOT / "data" / "ashare_multifactor_summary.json", 'w', encoding='utf-8') as f:
    json.dump(summary_data, f, ensure_ascii=False, indent=2)

print(f"\n[Summary] Metrics saved to {PROJECT_ROOT / 'data' / 'ashare_multifactor_summary.json'}")
