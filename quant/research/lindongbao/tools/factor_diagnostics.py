#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""诊断: atr_pct_48 的预测力是"静态风格暴露"还是"时序可预测性"?
检验1: 截面排名的时序自相关 (高=排序稳定=静态暴露)
检验2: 各标的出现在多空腿的频率 (若恒定则确认静态暴露)
检验3: 去均值 (demean) 后的截面 IC
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
# ── research 结构层垫片 (2026-09-21 分层搬迁注入): 跨目录兄弟模块裸名可解析 ──
import pathlib as _pl
_RSEARCH = _pl.Path(__file__).resolve().parent
while _RSEARCH.name != "research" and _RSEARCH != _RSEARCH.parent:
    _RSEARCH = _RSEARCH.parent
for _sub in ("", "lindongbao", "hanging_garden", "lindongbao/tools", "lindongbao/studies",
             "hanging_garden/tools", "hanging_garden/studies"):
    _cand = (_RSEARCH / _sub) if _sub else _RSEARCH
    _sp = str(_cand)
    if _cand.is_dir() and _sp not in sys.path:
        sys.path.insert(0, _sp)
# ── 垫片结束 ──
from factor_miner import (
    load_universe, load_ohlcv, build_panel, cross_sectional_ic, f_atr_pct,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

H = 3
P = 48

data = {}
for sym in load_universe():
    df = load_ohlcv(sym)
    if not df.empty:
        data[sym] = df

panel = build_panel(data, f_atr_pct, P, H)
panel = panel.dropna(subset=["factor", "fwd"])
print(f"标的 {len(data)} 只, panel 行数 {len(panel)}, 期数 {panel['ts'].nunique()}\n")

# ---- 检验1: 截面排名的时序自相关 ----
panel["cs_rank"] = panel.groupby("ts")["factor"].rank(pct=True)
ts_list = sorted(panel["ts"].unique())
rank_ac = []
for i in range(1, len(ts_list)):
    a = panel[panel["ts"] == ts_list[i - 1]].set_index("symbol")["cs_rank"]
    b = panel[panel["ts"] == ts_list[i]].set_index("symbol")["cs_rank"]
    common = a.index.intersection(b.index)
    if len(common) >= 5:
        rank_ac.append(a.loc[common].corr(b.loc[common]))
print("=== 检验1: 截面排名的一阶时序自相关 ===")
print(f"  均值 {np.nanmean(rank_ac):.4f}  中位 {np.nanmedian(rank_ac):.4f}")
print("  解读: >0.99 表示排序几乎不变(纯静态暴露); 0.9 左右表示慢变")
print("        (对比: 同期 rev_6 反转因子的排序自相关通常 <0.5)")

# ---- 对照: rev_6 的排序自相关 ----
from factor_miner import f_reversal
panel_r = build_panel(data, f_reversal, 6, H).dropna(subset=["factor", "fwd"])
panel_r["cs_rank"] = panel_r.groupby("ts")["factor"].rank(pct=True)
ts_r = sorted(panel_r["ts"].unique())
rac_r = []
for i in range(1, len(ts_r)):
    a = panel_r[panel_r["ts"] == ts_r[i - 1]].set_index("symbol")["cs_rank"]
    b = panel_r[panel_r["ts"] == ts_r[i]].set_index("symbol")["cs_rank"]
    c = a.index.intersection(b.index)
    if len(c) >= 5:
        rac_r.append(a.loc[c].corr(b.loc[c]))
print(f"  对照 rev_6 : 均值 {np.nanmean(rac_r):.4f}")

# ---- 检验2: 多空腿的标的频率 ----
print("\n=== 检验2: 各标的出现在多空腿的频率 (Top/Bottom 20%) ===")
g = panel.groupby("ts")
n_ts = panel["ts"].nunique()
n_sym = panel["ts"].value_counts().median()
k = max(1, int(n_sym * 0.2))
long_cnt, short_cnt = {}, {}
for ts, grp in g:
    if len(grp) < 5:
        continue
    r = grp.sort_values("factor")
    for s in r["symbol"].head(k):
        short_cnt[s] = short_cnt.get(s, 0) + 1
    for s in r["symbol"].tail(k):
        long_cnt[s] = long_cnt.get(s, 0) + 1
freq = pd.DataFrame({
    "long": pd.Series(long_cnt) / n_ts,
    "short": pd.Series(short_cnt) / n_ts,
}).fillna(0).sort_values("long", ascending=False)
print(f"  (共 {n_ts} 期, 每期多空各 {k} 只)")
print(f"  {'标的':<14} {'做多频率':>9} {'做空频率':>9}")
for s, r in freq.head(8).iterrows():
    print(f"  {s:<14} {r['long']:>9.1%} {r['short']:>9.1%}")
print("  ...")
for s, r in freq.tail(5).iterrows():
    print(f"  {s:<14} {r['long']:>9.1%} {r['short']:>9.1%}")
print(f"\n  做多频率>80%的标的数: {(freq['long']>0.8).sum()}")
print(f"  做空频率>80%的标的数: {(freq['short']>0.8).sum()}")
print("  解读: 若大量标的长期锁定在同一腿, 则为静态暴露 (赚的是风格 beta)")

# ---- 检验3: demean 后的 IC ----
print("\n=== 检验3: 去除标的自身水平 (demean) 后的截面 IC ===")
ic_raw = cross_sectional_ic(panel, 5)
p2 = panel.copy()
# 扩展窗口去均值 (仅用历史, 无前视)
p2 = p2.sort_values(["symbol", "ts"])
p2["f_dm"] = p2.groupby("symbol")["factor"].transform(
    lambda s: s - s.expanding(min_periods=50).mean())
p3 = p2.dropna(subset=["f_dm"]).copy()
p3["factor"] = p3["f_dm"]
p3 = p3[["ts", "symbol", "factor", "fwd"]].reset_index(drop=True)
ic_dm = cross_sectional_ic(p3, 5)

print(f"  原始  atr_pct_48 : IC={ic_raw.mean():+.4f}  t={ic_raw.mean()/ic_raw.std()*np.sqrt(len(ic_raw)):+.1f}  n={len(ic_raw)}")
print(f"  去均值后          : IC={ic_dm.mean():+.4f}  t={ic_dm.mean()/ic_dm.std()*np.sqrt(len(ic_dm)):+.1f}  n={len(ic_dm)}")
keep = ic_dm.mean() / ic_raw.mean() * 100
print(f"  IC 保留率: {keep:.0f}%")
print("  解读: 保留率低 => 预测力主要来自横截面水平差异(静态暴露)")

# ---- 检验4: LS 收益 vs 市场收益 (beta 暴露) ----
print("\n=== 检验4: 多空组合收益与市场平均收益的相关性 ===")
piv = panel.pivot_table(index="ts", columns="symbol", values="factor")
fwd_piv = panel.pivot_table(index="ts", columns="symbol", values="fwd")
mkt = fwd_piv.mean(axis=1)
rk = piv.rank(axis=1, pct=True)
top_mask = rk >= 0.8
bot_mask = rk <= 0.2
ls = (fwd_piv.where(top_mask).mean(axis=1) - fwd_piv.where(bot_mask).mean(axis=1))
both = pd.concat([ls.rename("ls"), mkt.rename("mkt")], axis=1).dropna()
corr = both["ls"].corr(both["mkt"])
beta = both["ls"].cov(both["mkt"]) / both["mkt"].var()
print(f"  相关系数 = {corr:+.4f}")
print(f"  beta     = {beta:+.4f}")
print("  解读: 相关性/beta 显著为正 => 组合含未对冲的市场方向暴露")