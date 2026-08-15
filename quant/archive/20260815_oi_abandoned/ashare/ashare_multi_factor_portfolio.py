"""
XNLH Quantitative A-Share Multi-Factor Composite Strategy (5-Pillar Staggered Architecture)
=============================================================================================
Combines 5 top-ranked, high-ICIR orthogonal factors:
1. Alpha_ATR_Compression_Vol_Surge (ICIR: +4.74, Win: 65.9%) — 爆发起爆点
2. Alpha_Corr_Price_Vol_Reversal    (ICIR: +4.00, Win: 59.5%) — 价量背离杀跌出清
3. Alpha_Lower_Wick_Absorption     (ICIR: +3.04, Win: 57.1%) — 下影线恐慌吸筹
4. Alpha_Deep_Value_Oversold_60D   (ICIR: +2.84, Win: 57.4%) — 60日通道下轨深度价值
5. Alpha_Range_Stability_20D       (ICIR: +2.55, Win: 58.1%) — 低波抗跌防守底仓

Features:
- Daily Cross-Sectional 3-Sigma Winsorization + Z-Score
- 5-Slice Staggered Weekly Rebalancing (Slashes turnover by 80%)
- Full Friction Simulation (0.05% Stamp Tax + 0.02% Comm + 0.05% Slippage = 0.12% roundtrip)
- Complete Calendar Year Breakdown (2022 - 2026)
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
print(f"[Engine] Loaded CSI 1000 Panel: {len(panel_df):,} rows across {panel_df['symbol'].nunique()} stocks.\n")

engine = AShareFactorEngine(panel_df)

# Define 5 Core Orthogonal Pillars with Direction
PILLARS = [
    {
        "name": "P1_Vol_Compression_Surge",
        "label": "波幅收缩放量突破",
        "icir": 4.74,
        "direction": -1,  # Raw IC is negative -> invert to get positive alpha
        "expression": {"op": "mul", "args": [{"op": "div", "args": [1.0, {"op": "add", "args": [{"op": "rmean", "args": [{"feature": "hl_ratio"}], "window": 10}, 0.001]}]}, {"op": "zscore", "args": [{"feature": "volume"}], "window": 20}]}
    },
    {
        "name": "P2_PV_Negative_Corr",
        "label": "价量背离恐慌出清",
        "icir": 4.00,
        "direction": +1,
        "expression": {"op": "neg", "args": [{"op": "corr", "args": [{"feature": "close"}, {"feature": "volume"}], "window": 10}]}
    },
    {
        "name": "P3_Lower_Wick_Absorption",
        "label": "下影线恐慌吸筹",
        "icir": 3.04,
        "direction": -1,  # Inverted for positive expected return
        "expression": {"op": "div", "args": [{"op": "sub", "args": [{"op": "min", "args": [{"feature": "open"}, {"feature": "close"}]}, {"feature": "low"}]}, {"op": "add", "args": [{"feature": "hl_ratio"}, 0.001]}]}
    },
    {
        "name": "P4_Deep_Value_60D",
        "label": "60日通道下轨超跌",
        "icir": 2.84,
        "direction": +1,
        "expression": {"op": "sub", "args": [1.0, {"op": "ts_rank", "args": [{"feature": "close"}], "window": 60}]}
    },
    {
        "name": "P5_Low_Amplitude_Defense",
        "label": "20日低波抗跌防守",
        "icir": 2.55,
        "direction": +1,
        "expression": {"op": "neg", "args": [{"op": "rmean", "args": [{"feature": "hl_ratio"}], "window": 20}]}
    }
]

print("=" * 100)
print("  【XNLH A 股 5 支柱多因子合成系统 (5-Pillar Alpha Ensemble)】")
print("=" * 100)

# 1. Compute Factor Series & Standardize
factor_dfs = {}
for p in PILLARS:
    raw = engine.compute_factor_panel(p["expression"])
    aligned = pd.DataFrame({'ts': engine.df['ts'], 'symbol': engine.df['symbol'], 'val': raw})
    
    # 3-Sigma Winsorization + Cross-Sectional Z-Score
    def _standardize(s):
        mean, std = s.mean(), s.std()
        clipped = np.clip(s, mean - 3 * std, mean + 3 * std)
        return (clipped - clipped.mean()) / (clipped.std() + 1e-8)
    
    z = aligned.groupby('ts')['val'].transform(_standardize) * p["direction"]
    factor_dfs[p["name"]] = z

df_factors = pd.DataFrame(factor_dfs)

# 2. Correlation Matrix
print("\n[Phase 1] 因子间相关性矩阵 (Cross-Sectional Correlation Matrix):")
corr_matrix = df_factors.corr().round(3)
print(corr_matrix.to_string())

# 3. Composite Score (ICIR-Weighted or Equal-Weighted)
weights = np.array([p["icir"] for p in PILLARS])
weights = weights / weights.sum()
print("\n[Phase 2] 因子加权权重 (ICIR Weights):")
for p, w in zip(PILLARS, weights):
    print(f"  • {p['name']} ({p['label']}): {w*100:.1f}%")

engine.df['composite_score'] = sum(df_factors[p["name"]] * w for p, w in zip(PILLARS, weights))

# 4. Run 5-Slice Staggered Portfolio Simulation
print("\n[Phase 3] 运行 5 组分批轮动（Staggered Slices）实盘模拟 (含 0.12% 交易摩擦)...")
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
    ranked_symbols = day_df.sort_values('composite_score', ascending=False)['symbol'].tolist()
    target_stocks = set(ranked_symbols[:n_target])
    
    if not daily_dates or daily_dates[-1] != next_ts:
        daily_dates.append(next_ts)
    
    # Update each slice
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

# Combine into master daily performance
min_len = min(len(daily_slice_rets[k]) for k in range(5))
combined_net_ret = np.mean([daily_slice_rets[k][:min_len] for k in range(5)], axis=0)
combined_turnover = np.mean([daily_slice_turnovers[k][:min_len] for k in range(5)], axis=0)
aligned_dates = pd.to_datetime(daily_dates[:min_len])

# Calculate Benchmark return (CSI 1000 Equal-Weight daily return)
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
df_perf['cum_bmk'] = (1.0 + df_perf['bmk_ret']).cumprod()
df_perf['cum_excess'] = (1.0 + df_perf['excess_ret']).cumprod()

peak_net = df_perf['cum_net'].cummax()
mdd_net = ((df_perf['cum_net'] - peak_net) / peak_net).min()

peak_excess = df_perf['cum_excess'].cummax()
mdd_excess = ((df_perf['cum_excess'] - peak_excess) / peak_excess).min()

print("\n" + "=" * 100)
print(f"  【全周期回测指标 (2022-2026，共 {len(df_perf)} 个交易日，扣除全额摩擦)】")
print("=" * 100)
print(f"  • Top 10% 扣费后净年化收益 : {ann_net * 100:+.2f}%")
print(f"  • 中证 1000 基准年化收益   : {ann_bmk * 100:+.2f}%")
print(f"  • 纯 Alpha 年化超额收益   : {ann_excess * 100:+.2f}%")
print(f"  • 信息比率 (Information Ratio): {ir:.2f}")
print(f"  • 扣费后夏普比率 (Sharpe Ratio): {sharpe:.2f}")
print(f"  • 超额日胜率 (Excess Win%): {win_rate * 100:.1f}%")
print(f"  • 年化双边换手率 (Turnover): {ann_turnover:.1f}x (年摩擦仅 {ann_turnover*FEE_RATE*100:.2f}%)")
print(f"  • 策略净值最大回撤 (Max DD) : {mdd_net * 100:.2f}%")
print(f"  • 超额收益最大回撤 (Excess DD): {mdd_excess * 100:.2f}%\n")

# 5. Calendar Year Breakdown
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
