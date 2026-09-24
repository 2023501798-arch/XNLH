#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
拆解头部做市商的 edge 来源 —— 三个假设, 用现有数据判别
=====================================================================
背景 (FINDINGS 2026-09-18)
--------------------------
全局 15s edge 均值 **−0.153bp** (亏), 但头部做市商稳定 **+1.0 ~ +1.7bp**。
同一个市场、同一个 0.29bp 费率, 差异从哪来?

三个候选假设
------------
  H1 标的差异    头部做市商集中在少数标的, 而那些标的本身更好做
  H2 对手方构成  头部做市商的成交对手方**毒性更低** (规避了知情流)
  H3 成交时状态  头部做市商在**价差更宽**时成交

方法
----
1. 给每个**主动方地址**算毒性分: 它对做市方造成的 15s edge 均值
2. 对每个**做市方地址**, 算其对手方的加权平均毒性 —— **留一法 (leave-one-out)**:
   算某个 taker 的毒性时**剔除**与该 maker 的成交, 否则会自我循环
   (大做市商的成交占了对手方样本的一大块)
3. 按做市商 edge 分四分位, 比较三组特征
4. 看哪个特征与 edge 的相关性最强

口径
----
- 复用 `maker_econ.py` 的加载与对齐 (L2 变化触发, 中位陈旧 2.7s)
- 只统计成交笔数 >= MIN_FILLS 的做市方地址 (小样本的 edge 是噪声)
- 对手方毒性用 k=15s

用法
----
python3 quant/research/hanging_garden/studies/maker_edge_source.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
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

from maker_econ import (  # noqa: E402
    load_l2, load_trades, attach_mid, HORIZONS_S, MAKER_FEE_BP,
)

MIN_FILLS = 500
EDGE_K = 15


def build() -> pd.DataFrame:
    l2 = load_l2()
    tr = load_trades()
    df = attach_mid(tr, l2, 0, "0",
                    cols=("mid", "bid1_px", "ask1_px", "sp_bps"))
    for k in HORIZONS_S:
        df = attach_mid(df, l2, k * 1000, str(k))
    d = df[df[f"mid{EDGE_K}"].notna() & df["mid0"].notna()].copy()
    d["s"] = np.where(d["side"] == "A", 1.0, -1.0)
    for k in (0, EDGE_K):
        d[f"edge{k}"] = d["s"] * (d[f"mid{k}"] - d["px"]) / d["px"] * 1e4
    return d


def maker_features(d: pd.DataFrame) -> pd.DataFrame:
    """每个做市方地址: edge / 对手方 LOO 毒性 / 成交时价差 / 买卖平衡 / 标的集中度。"""
    pair = (d.groupby(["maker", "taker"])
              .agg(s=(f"edge{EDGE_K}", "sum"), c=(f"edge{EDGE_K}", "size")))
    tot = d.groupby("taker").agg(S=(f"edge{EDGE_K}", "sum"),
                                 C=(f"edge{EDGE_K}", "size"))
    pair = pair.reset_index()
    pair = pair.join(tot, on="taker")

    rows = []
    for m, g in d.groupby("maker"):
        if len(g) < MIN_FILLS:
            continue
        sub = pair[pair["maker"] == m]
        S_ex = sub["S"].to_numpy() - sub["s"].to_numpy()
        C_ex = sub["C"].to_numpy() - sub["c"].to_numpy()
        ok = C_ex > 0
        tox = np.nan
        if ok.sum():
            tox = float(np.average(S_ex[ok] / C_ex[ok],
                                   weights=sub["c"].to_numpy()[ok]))
        sym_share = g["sym"].value_counts(normalize=True)
        rows.append(dict(
            maker=m,
            n=len(g),
            edge=g[f"edge{EDGE_K}"].mean(),
            e0=g["edge0"].mean(),
            cpty_tox=tox,
            sp=g["sp_bps0"].mean(),
            buy_share=(g["side"] == "A").mean() * 100,
            top_sym=sym_share.index[0],
            top_sym_share=sym_share.iloc[0] * 100,
            n_sym=g["sym"].nunique(),
        ))
    return pd.DataFrame(rows)


def main() -> int:
    print("=" * 112)
    print("  拆解头部做市商的 edge 来源 —— H1 标的 / H2 对手方毒性 / H3 成交时价差")
    print("=" * 112)

    d = build()
    print(f"  成交 {len(d):,} 笔 | 做市方 {d['maker'].nunique():,} 个地址 | "
          f"主动方 {d['taker'].nunique():,} 个地址")
    print(f"  全局 k={EDGE_K}s edge 均值 {d[f'edge{EDGE_K}'].mean():+.3f}bp")

    f = maker_features(d)
    print(f"  纳入分析 (做市笔数 >= {MIN_FILLS}): **{len(f)} 个做市方地址**\n")

    # ---------------- 四分位对比 ----------------
    f = f.sort_values("edge", ascending=False).reset_index(drop=True)
    q = max(1, len(f) // 4)
    groups = [("头部 Q1", f.iloc[:q]), ("Q2", f.iloc[q:2 * q]),
              ("Q3", f.iloc[2 * q:3 * q]), ("尾部 Q4", f.iloc[3 * q:])]
    print("-" * 112)
    print("  按做市 edge 分四分位")
    print("-" * 112)
    print(f"  {'分组':<10}{'地址数':>7}{'edge(bp)':>10}{'捕获价差':>10}"
          f"{'对手方毒性':>12}{'成交时价差':>12}{'主动买占比%':>13}"
          f"{'标的数':>8}{'最大标的占比%':>14}")
    for name, g in groups:
        if g.empty:
            continue
        print(f"  {name:<10}{len(g):>7}{g['edge'].mean():>+10.3f}"
              f"{g['e0'].mean():>+10.3f}"
              f"{g['cpty_tox'].mean():>+12.3f}{g['sp'].mean():>12.3f}"
              f"{g['buy_share'].mean():>13.1f}{g['n_sym'].mean():>8.1f}"
              f"{g['top_sym_share'].mean():>14.1f}")

    # ---------------- 相关性 ----------------
    print("\n" + "-" * 112)
    print("  哪个特征最能解释做市 edge? (地址级相关, n=%d)" % len(f))
    print("-" * 112)
    for col, label in (("e0", "捕获价差 k=0 (H4)"),
                       ("cpty_tox", "对手方毒性 (H2)"),
                       ("sp", "成交时价差 (H3)"),
                       ("top_sym_share", "标的集中度 (H1)"),
                       ("n_sym", "涉及标的数"),
                       ("buy_share", "主动买占比"),
                       ("n", "做市笔数")):
        v = f[[col, "edge"]].dropna()
        if len(v) < 5:
            continue
        r = float(np.corrcoef(v[col], v["edge"])[0, 1])
        mark = "★" if abs(r) > 0.5 else "·" if abs(r) > 0.25 else " "
        print(f"  {label:<20}{col:<16}r = {r:>+7.3f}   {mark}")

    # ---------------- 头部明细 ----------------
    print("\n" + "-" * 112)
    print("  头部 12 个做市商明细")
    print("-" * 112)
    print(f"  {'地址':<46}{'笔数':>8}{'edge':>9}{'对手毒性':>10}"
          f"{'价差':>8}{'标的数':>7}  主力标的")
    for _, r in f.head(12).iterrows():
        print(f"  {r['maker']:<46}{int(r['n']):>8}{r['edge']:>+9.3f}"
              f"{r['cpty_tox']:>+10.3f}{r['sp']:>8.3f}{int(r['n_sym']):>7}"
              f"  {r['top_sym']}({r['top_sym_share']:.0f}%)")

    # ---------------- 分标的再确认 ----------------
    print("\n" + "-" * 112)
    print("  H1 旁证: 头部做市商是否集中在特定标的? (标的级 edge 与笔数)")
    print("-" * 112)
    top_makers = set(f.head(q)["maker"])
    d["is_top"] = d["maker"].isin(top_makers)
    print(f"  {'标的':<7}{'总笔数':>10}{'头部占比%':>11}{'全局edge':>10}"
          f"{'头部edge':>10}{'非头部edge':>11}")
    for sym, g in d.groupby("sym"):
        tp = g[g["is_top"]][f"edge{EDGE_K}"]
        ot = g[~g["is_top"]][f"edge{EDGE_K}"]
        if len(g) < 200:
            continue
        print(f"  {sym:<7}{len(g):>10,}{g['is_top'].mean() * 100:>11.1f}"
              f"{g[f'edge{EDGE_K}'].mean():>+10.3f}"
              f"{(tp.mean() if len(tp) else float('nan')):>+10.3f}"
              f"{(ot.mean() if len(ot) else float('nan')):>+11.3f}")

    # ---------------- 证伪 H2: 控制标的与时段后还成立吗 ----------------
    print("\n" + "-" * 112)
    print("  ★ 证伪 H2: 控制「标的 × 小时」后, 头部做市商的对手方毒性还更低吗?")
    print("-" * 112)
    pair2 = (d.groupby(["maker", "taker"])
               .agg(p_s=(f"edge{EDGE_K}", "sum"), p_c=(f"edge{EDGE_K}", "size"))
               .reset_index())
    tot2 = d.groupby("taker").agg(S=(f"edge{EDGE_K}", "sum"),
                                  C=(f"edge{EDGE_K}", "size"))
    dd = d.merge(pair2, on=["maker", "taker"], how="left")
    dd = dd.merge(tot2, on="taker", how="left")
    den = (dd["C"] - dd["p_c"]).replace(0, np.nan)
    dd["tox_excl"] = (dd["S"] - dd["p_s"]) / den
    dd["is_top"] = dd["maker"].isin(top_makers)
    dd["hour"] = (dd["ts"] // 3_600_000)

    print(f"  逐笔对手方毒性 (留一): 头部 {dd[dd['is_top']]['tox_excl'].mean():+.3f}bp"
          f" | 非头部 {dd[~dd['is_top']]['tox_excl'].mean():+.3f}bp"
          f" | 差 {dd[dd['is_top']]['tox_excl'].mean() - dd[~dd['is_top']]['tox_excl'].mean():+.3f}bp")
    print()
    print("  —— 组内 (标的 × 小时) 配对差: 头部 − 非头部 ——")
    cell = (dd.dropna(subset=["tox_excl"])
              .groupby(["sym", "hour", "is_top"])["tox_excl"].mean()
              .unstack("is_top")
              .rename(columns={False: "non_top", True: "top"}))
    if "top" in cell.columns and "non_top" in cell.columns:
        cell = cell.dropna()
        diff = cell["top"] - cell["non_top"]
        print(f"  有效格子 {len(cell)} 个 (同时有头部与非头部成交)")
        print(f"  组内差 均值 {diff.mean():+.3f}bp | 中位 {diff.median():+.3f}bp | "
              f"头部更低的格子占比 {(diff < 0).mean() * 100:.1f}%")
        print()
        print(f"  {'标的':<7}{'格子':>6}{'组内差均值':>12}{'头部更低占比':>14}")
        for sym, g in diff.groupby(level=0):
            print(f"  {sym:<7}{len(g):>6}{g.mean():>+12.3f}"
                  f"{(g < 0).mean() * 100:>13.1f}%")
        print()
        print("  读法: 若组内差显著为负 → 控制标的与时段后 H2 仍成立 (头部确实在挑对手方);")
        print("        若组内差 ≈ 0 → r=0.828 是**机械相关** (同一批成交事件的两个投影), H2 不成立")
    else:
        print("  ⚠ 无有效配对格子")

    # ---------------- ★ 稳健性: 分半存活 ----------------
    print("\n" + "-" * 112)
    print("  ★ 稳健性: 前半场排出来的头部, 在后半场还是头部吗?")
    print("-" * 112)
    tmid = float(d["ts"].median())
    ha = (d[d["ts"] <= tmid].groupby("maker")[f"edge{EDGE_K}"]
          .agg(["mean", "size"]).add_suffix("_a"))
    hb = (d[d["ts"] > tmid].groupby("maker")[f"edge{EDGE_K}"]
          .agg(["mean", "size"]).add_suffix("_b"))
    j = ha.join(hb, how="inner")
    j = j[(j["size_a"] >= 200) & (j["size_b"] >= 200)]
    print(f"  两半各 >=200 笔的做市方: {len(j)} 个")
    if len(j) >= 10:
        r = float(np.corrcoef(j["mean_a"], j["mean_b"])[0, 1])
        print(f"  前后半 edge 相关: r = {r:+.3f}")
        k = max(1, len(j) // 4)
        j = j.sort_values("mean_a", ascending=False)
        top_a = set(j.index[:k])
        bot_a = set(j.index[-k:])
        print()
        print(f"  {'前半分组':<12}{'个数':>6}{'后半 edge':>12}{'仍在前半 25% 内':>18}")
        for lbl, s in (("前半头部", top_a), ("前半尾部", bot_a)):
            sub = j.loc[j.index.isin(s)]
            print(f"  {lbl:<12}{len(sub):>6}{sub['mean_b'].mean():>+12.3f}")
        top_b = set(j.sort_values("mean_b", ascending=False).index[:k])
        survive = len(top_a & top_b) / max(len(top_a), 1) * 100
        print(f"\n  前半头部在后半仍进前 25% 的比例: {survive:.0f}% (随机期望 25%)")
        print("  → 若显著高于 25%, 说明做市 edge 是**稳定的能力差异**, 不是运气")
    else:
        print("  ⚠ 样本不足")

    print("\n" + "=" * 112)
    print("  提醒")
    print("=" * 112)
    print(f"  · 对手方毒性已用**留一法** (算 taker 毒性时剔除与该 maker 的成交), 避免自我循环")
    print("  · 地址级相关只有 %d 个点, 相关系数本身不稳; 看的是量级不是精确值" % len(f))
    print("  · 头部是**从数据里挑出来的**, 存在选择偏差 —— 但 8000+ 笔的 30σ 不是运气")
    print("=" * 112)
    return 0


if __name__ == "__main__":
    sys.exit(main())
