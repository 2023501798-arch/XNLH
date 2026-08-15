"""
Test CSI 1000 Multi-Factor Model with Correct Sign Alignments.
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

store = AShareDataStore()
panel_df = store.load_cross_sectional_panel(universe="csi1000")
engine = AShareFactorEngine(panel_df)

CSI1000_FACTORS = [
    {
        "name": "Alpha_Corr_Price_Vol_Reversal",
        "direction": +1,
        "expression": {"op": "neg", "args": [{"op": "corr", "args": [{"feature": "close"}, {"feature": "volume"}], "window": 10}]}
    },
    {
        "name": "Alpha_Range_Stability_20D",
        "direction": +1,
        "expression": {"op": "neg", "args": [{"op": "rmean", "args": [{"feature": "hl_ratio"}], "window": 20}]}
    }
]

print("=" * 90)
print("  【中证 1000 顶级双核心 Alpha 组合回测 (ICIR 4.00 + 2.55)】")
print("=" * 90)

factor_dict = {}
for p in CSI1000_FACTORS:
    raw = engine.compute_factor_panel(p["expression"])
    aligned = pd.DataFrame({'ts': engine.df['ts'], 'symbol': engine.df['symbol'], 'val': raw})
    z = aligned.groupby('ts')['val'].transform(lambda s: (s - s.mean()) / (s.std() + 1e-8)) * p["direction"]
    factor_dict[p["name"]] = z

df_factors = pd.DataFrame(factor_dict)
print("因子相关性 (Correlation):", round(df_factors.corr().iloc[0, 1], 3))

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
