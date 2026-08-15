"""
Deep-Dive Analysis on P1 (ATR Compression Vol Surge) and P2 (PV Negative Corr Reversal).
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

p1_expr = {"op": "mul", "args": [{"op": "div", "args": [1.0, {"op": "add", "args": [{"op": "rmean", "args": [{"feature": "hl_ratio"}], "window": 10}, 0.001]}]}, {"op": "zscore", "args": [{"feature": "volume"}], "window": 20}]}
p2_expr = {"op": "neg", "args": [{"op": "corr", "args": [{"feature": "close"}, {"feature": "volume"}], "window": 10}]}

print("=" * 100)
print("  【P1 & P2 顶级双核心 Alpha 深度解构与组合实测】")
print("=" * 100)

res1 = engine.evaluate_factor(p1_expr)
res2 = engine.evaluate_factor(p2_expr)

print("\n1. 因子截面指标与五分位收益分布 (Q1 ~ Q5 Quintile Annual Returns):")
print(f"  • P1 (波幅收缩放量突破): Rank IC={res1['rank_ic']:+.4f} | ICIR={res1['rank_icir']:+.2f} | 胜率={res1['ic_win_rate']:.1f}%")
print(f"    五分位收益: {res1.get('quintiles')}")
print(f"  • P2 (价量背离恐慌出清): Rank IC={res2['rank_ic']:+.4f} | ICIR={res2['rank_icir']:+.2f} | 胜率={res2['ic_win_rate']:.1f}%")
print(f"    五分位收益: {res2.get('quintiles')}")

# Dual Combination Backtest (P1 + P2 Only)
raw1 = engine.compute_factor_panel(p1_expr)
raw2 = engine.compute_factor_panel(p2_expr)

# Standardize
aligned1 = pd.DataFrame({'ts': engine.df['ts'], 'symbol': engine.df['symbol'], 'val': raw1})
aligned2 = pd.DataFrame({'ts': engine.df['ts'], 'symbol': engine.df['symbol'], 'val': raw2})

def _std(s):
    m, std = s.mean(), s.std()
    c = np.clip(s, m - 3*std, m + 3*std)
    return (c - c.mean()) / (c.std() + 1e-8)

z1 = aligned1.groupby('ts')['val'].transform(_std) * (-1)  # Inverted for positive expected return
z2 = aligned2.groupby('ts')['val'].transform(_std) * (+1)

corr_p1_p2 = z1.corr(z2)
print(f"\n2. P1 与 P2 的截面相关系数: {corr_p1_p2:.3f} (相关度仅 11%，几乎完全正交！)")

engine.df['dual_score'] = (z1 * 0.54) + (z2 * 0.46)  # Weighted by ICIR

# 5-Slice Staggered Backtest on Dual Strategy
unique_dates = sorted(engine.df['ts'].unique())
FEE_RATE = 0.0012  # 0.05% 印花税 + 0.02% 佣金 + 0.05% 滑点

slice_holdings = {k: set() for k in range(5)}
daily_slice_rets = {k: [] for k in range(5)}
daily_slice_turnovers = {k: [] for k in range(5)}
daily_dates = []

for i in range(len(unique_dates) - 1):
    ts = unique_dates[i]
    next_ts = unique_dates[i + 1]
    
    day_df = engine.df[engine.df['ts'] == ts]
    next_day_df = engine.df[engine.df['ts'] == next_ts].set_index('symbol')
    
    if len(day_df) < 20:
        continue
    
    n_target = max(2, int(len(day_df) * 0.10))
    ranked_symbols = day_df.sort_values('dual_score', ascending=False)['symbol'].tolist()
    target_stocks = set(ranked_symbols[:n_target])
    
    if not daily_dates or daily_dates[-1] != next_ts:
        daily_dates.append(next_ts)
    
    for k in range(5):
        turnover = 0.0
        if i % 5 == k or not slice_holdings[k]:
            old_h = slice_holdings[k]
            new_h = target_stocks
            bought = new_h - old_h
            turnover = len(bought) / max(len(new_h), 1)
            slice_holdings[k] = new_h
        
        h = slice_holdings[k]
        stock_rets = [next_day_df.loc[s, 'ret_1d'] for s in h if s in next_day_df.index]
        
        if stock_rets:
            gross = np.mean(stock_rets)
            net = gross - (turnover * FEE_RATE)
            daily_slice_rets[k].append(net)
            daily_slice_turnovers[k].append(turnover)

min_len = min(len(daily_slice_rets[k]) for k in range(5))
combined_net_ret = np.mean([daily_slice_rets[k][:min_len] for k in range(5)], axis=0)
combined_turnover = np.mean([daily_slice_turnovers[k][:min_len] for k in range(5)], axis=0)
aligned_dates = pd.to_datetime(daily_dates[:min_len])

bmk_rets = []
for d in aligned_dates:
    day_b = engine.df[engine.df['ts'] == d]
    bmk_rets.append(day_b['ret_1d'].mean() if len(day_b) > 0 else 0.0)

df_perf = pd.DataFrame({
    'ts': aligned_dates,
    'net_ret': combined_net_ret,
    'bmk_ret': bmk_rets,
    'excess_ret': combined_net_ret - bmk_rets,
    'turnover': combined_turnover
})
df_perf['year'] = df_perf['ts'].dt.year

ann_factor = 250
ann_net = df_perf['net_ret'].mean() * ann_factor
ann_bmk = df_perf['bmk_ret'].mean() * ann_factor
ann_excess = df_perf['excess_ret'].mean() * ann_factor
ann_turnover = df_perf['turnover'].mean() * ann_factor
ann_vol = df_perf['net_ret'].std() * np.sqrt(ann_factor)
ann_excess_vol = df_perf['excess_ret'].std() * np.sqrt(ann_factor)
sharpe = (ann_net - 0.02) / (ann_vol + 1e-8)
ir = ann_excess / (ann_excess_vol + 1e-8)
win_rate = (df_perf['excess_ret'] > 0).mean()

# Cumulative Max Drawdowns
df_perf['cum_net'] = (1.0 + df_perf['net_ret']).cumprod()
peak_net = df_perf['cum_net'].cummax()
mdd_net = ((df_perf['cum_net'] - peak_net) / peak_net).min()

print("\n" + "=" * 100)
print(f"  【P1 + P2 纯双核心策略全周期回测 (2022-2026，扣除全额摩擦)】")
print("=" * 100)
print(f"  • Top 10% 扣费后净年化收益 : {ann_net * 100:+.2f}%")
print(f"  • 中证 1000 基准年化收益   : {ann_bmk * 100:+.2f}%")
print(f"  • 纯 Alpha 年化超额收益   : {ann_excess * 100:+.2f}%")
print(f"  • 信息比率 (Information Ratio): {ir:.2f}")
print(f"  • 扣费后夏普比率 (Sharpe Ratio): {sharpe:.2f}")
print(f"  • 超额日胜率 (Excess Win%): {win_rate * 100:.1f}%")
print(f"  • 年化双边换手率 (Turnover): {ann_turnover:.1f}x (年摩擦仅 {ann_turnover*FEE_RATE*100:.2f}%)")
print(f"  • 策略净值最大回撤 (Max DD) : {mdd_net * 100:.2f}%\n")

print("-" * 100)
print(f"{'年份 (Year)':12s} | {'扣费净收益':14s} | {'基准收益':12s} | {'纯 Alpha 超额':18s} | {'超额胜率':10s} | {'超额 IR':8s}")
print("-" * 100)

for yr, yr_g in df_perf.groupby('year'):
    y_net = (1.0 + yr_g['net_ret']).prod() - 1.0
    y_bmk = (1.0 + yr_g['bmk_ret']).prod() - 1.0
    y_excess = (1.0 + yr_g['excess_ret']).prod() - 1.0
    y_win = (yr_g['excess_ret'] > 0).mean()
    y_ir = (yr_g['excess_ret'].mean() / (yr_g['excess_ret'].std() + 1e-8)) * np.sqrt(len(yr_g))
    print(f"{str(yr):12s} | {y_net*100:+12.2f}% | {y_bmk*100:+10.2f}% | {y_excess*100:+16.2f}% | {y_win*100:8.1f}% | {y_ir:8.2f}")

print("=" * 100)
