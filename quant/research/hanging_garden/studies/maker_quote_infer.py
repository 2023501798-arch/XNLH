#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
反向推理做市方的报价行为 —— 从成交反推「他们挂在哪、怎么调、什么节拍」
=====================================================================
能推什么 / 不能推什么
--------------------
**推不了**: 他们的**挂单**。HL `l2Book` 是聚合档位, **无地址归属** ——
          看不到谁把多少量挂在哪一档。
**能推**:   每笔成交 = 一次报价的投影。成交价 / 量 / 时间 / 方向, 四个维度都可反推。

四个问题
--------
  Q1 报价位置  成交价对应 L2 的哪一档 (bid1..5 / ask1..5 / 盘外)?
               → 他们在抢最前沿, 还是挂深档等?
  Q2 报价深度  成交价距 mid 的偏移 ÷ 当时半价差
               → ≈1.0 = 挂在 touch; >1 = 挂得比 touch 深
  Q3 库存策略  从成交反推净头寸 → 头寸是否驱动后续报价方向 (skew)?
  Q4 报价节拍  相邻成交的时间间隔分布 → 撤单/补单的频率

方法
----
- 用 L2 快照 (≤ 成交时刻, 中位陈旧 2.7s) 把成交价匹配到档位。
  L2 是**变化触发**的 —— 陈旧 2.7s 意味着这 2.7s 内盘口**没变**, 故匹配有效。
- 匹配容差: 相对 1e-9 (同一交易所价格)
- 做市方身份由 `side` 推出: side=A(主动卖) → 做市方=买方; side=B → 做市方=卖方

用法
----
python3 quant/research/hanging_garden/studies/maker_quote_infer.py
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

from maker_econ import load_l2, load_trades, attach_mid, HORIZONS_S  # noqa: E402

MIN_FILLS = 500
LEVEL_COLS = ([f"bid{i}_px" for i in range(1, 6)]
              + [f"ask{i}_px" for i in range(1, 6)])


def build() -> pd.DataFrame:
    l2 = load_l2()
    tr = load_trades()
    df = attach_mid(tr, l2, 0, "0", cols=tuple(["mid", "sp_bps", *LEVEL_COLS]))
    df = attach_mid(df, l2, 15_000, "15")
    d = df[df["mid0"].notna() & df["mid15"].notna()].copy()
    d["s"] = np.where(d["side"] == "A", 1.0, -1.0)
    return d


def tag_level(d: pd.DataFrame) -> pd.DataFrame:
    """把成交价匹配到 L2 档位: 1..5, 0 = 盘外。"""
    B = d[[f"bid{i}_px0" for i in range(1, 6)]].to_numpy(dtype=float)
    A = d[[f"ask{i}_px0" for i in range(1, 6)]].to_numpy(dtype=float)
    px = d["px"].to_numpy(dtype=float)
    is_buy = (d["side"] == "A").to_numpy()      # 做市方买入 → 成交在 bid 侧
    lvl = np.zeros(len(d), dtype=int)
    for i in range(5):
        col = np.where(is_buy, B[:, i], A[:, i])
        m = (lvl == 0) & np.isclose(px, col, rtol=1e-9)
        lvl[m] = i + 1
    d = d.copy()
    d["lvl"] = lvl
    d["off_book"] = lvl == 0
    d["off_bp"] = np.abs(px - d["mid0"].to_numpy()) / d["mid0"].to_numpy() * 1e4
    # 半价差 (由同一快照的 bid1/ask1 算, 不受陈旧影响 —— 内部自洽)
    hs = np.where(is_buy,
                  (d["mid0"] - d["bid1_px0"]) / d["mid0"] * 1e4,
                  (d["ask1_px0"] - d["mid0"]) / d["mid0"] * 1e4)
    d["half_sp"] = hs
    d["depth_ratio"] = d["off_bp"] / np.where(hs == 0, np.nan, hs)
    return d


def main() -> int:
    print("=" * 112)
    print("  反向推理做市方的报价行为")
    print("=" * 112)

    d = build()
    d = tag_level(d)
    print(f"  成交 {len(d):,} 笔 | 做市方 {d['maker'].nunique():,} 个")
    print(f"  成交价匹配上 L2 档位: {(~d['off_book']).mean() * 100:.2f}%"
          f"  (盘外 {d['off_book'].mean() * 100:.2f}%)")

    # ---------------- Q1 报价位置 ----------------
    print("\n" + "-" * 112)
    print("  Q1 报价位置: 成交价落在哪一档?")
    print("-" * 112)
    print(f"  {'档位':<10}{'占比%':>9}{'做市方买入%':>12}   说明")
    tot = len(d)
    for lv in range(0, 6):
        g = d[d["lvl"] == lv]
        if lv == 0:
            lbl, note = "盘外", "L2 快照只有 5 档; 也可能盘口已移动"
        else:
            lbl = f"L{lv}"
            note = "最前沿 (touch)" if lv == 1 else ("深档" if lv >= 3 else "")
        print(f"  {lbl:<10}{len(g) / tot * 100:>9.2f}"
              f"{(g['side'] == 'A').mean() * 100:>12.1f}   {note}")

    # ---------------- Q2 报价深度 ----------------
    print("\n" + "-" * 112)
    print("  Q2 报价深度: 成交价距 mid 的偏移 ÷ 当时半价差")
    print("-" * 112)
    r = d["depth_ratio"].replace([np.inf, -np.inf], np.nan).dropna()
    print(f"  全样本 n={len(r):,} | 均值 {r.mean():.3f} | 中位 {r.median():.3f} | "
          f"P25 {np.percentile(r, 25):.3f} | P75 {np.percentile(r, 75):.3f}")
    print(f"  比值 ≈1.0 → 挂在 touch; >1.0 → 挂得比 touch 深")
    print(f"  分布: <=0.9 占 {(r <= 0.9).mean() * 100:.1f}% | "
          f"0.9~1.1 占 {((r > 0.9) & (r <= 1.1)).mean() * 100:.1f}% | "
          f">1.1 占 {(r > 1.1).mean() * 100:.1f}%")

    # ---------------- 盘外成交的定性 ----------------
    print("\n" + "-" * 112)
    print("  ★ 盘外成交 (43.9%) 是「深档流动性」还是「盘口已移动」?")
    print("-" * 112)
    lo5 = d["bid5_px0"].to_numpy(dtype=float)
    hi5 = d["ask5_px0"].to_numpy(dtype=float)
    pxv = d["px"].to_numpy(dtype=float)
    d["beyond5"] = (pxv < lo5) | (pxv > hi5)
    ob = d[d["off_book"]]
    print(f"  盘外成交 {len(ob):,} 笔")
    print(f"    在 [bid5, ask5] **之外** (深于可见 5 档): "
          f"{ob['beyond5'].mean() * 100:.1f}%")
    print(f"    在 [bid5, ask5] **之内** (落在档位之间): "
          f"{(~ob['beyond5']).mean() * 100:.1f}%")
    inside = ob[~ob["beyond5"]]
    if len(inside):
        gap = inside["off_bp"]
        print(f"    档间成交的偏移: 中位 {gap.median():.3f}bp | P90 {np.percentile(gap, 90):.3f}bp")
        print(f"    (若很小 → 是 tick 舍入/半档; 若很大 → 盘口已移动)")
    deep = ob[ob["beyond5"]]
    if len(deep):
        print(f"    深档成交的偏移: 中位 {deep['off_bp'].median():.3f}bp")
    print()
    print("  读法: 若「之外」占多数 → 大量流动性挂在可见 5 档之外 (本数据集只采 5 档,")
    print("        看不到) → 档位匹配天然只能覆盖一半, 后续所有档位结论都要打折")

    # ---------------- 按做市商分层 ----------------
    print("\n" + "-" * 112)
    print("  ★ 按做市商看: 头部 vs 尾部的报价位置有区别吗?")
    print("-" * 112)
    d["edge"] = d["s"] * (d["mid15"] - d["px"]) / d["px"] * 1e4
    agg = d.groupby("maker").agg(
        n=("px", "size"), edge=("edge", "mean"),
        l1_share=("lvl", lambda s: (s == 1).mean() * 100),
        deep_share=("lvl", lambda s: (s >= 3).mean() * 100),
        off_share=("off_book", lambda s: s.mean() * 100),
        depth=("depth_ratio", "median"),
        half_sp=("half_sp", "mean"),
    )
    agg = agg[agg["n"] >= MIN_FILLS]
    print(f"  纳入 {len(agg)} 个做市方 (>= {MIN_FILLS} 笔)")
    q = max(1, len(agg) // 4)
    agg = agg.sort_values("edge", ascending=False)
    print(f"  {'分组':<10}{'地址数':>7}{'edge':>9}{'L1占比%':>10}"
          f"{'深档占比%':>11}{'盘外占比%':>11}{'深度比':>9}{'半价差':>9}")
    for name, g in (("头部 Q1", agg.iloc[:q]), ("Q2", agg.iloc[q:2 * q]),
                    ("Q3", agg.iloc[2 * q:3 * q]), ("尾部 Q4", agg.iloc[3 * q:])):
        if g.empty:
            continue
        print(f"  {name:<10}{len(g):>7}{g['edge'].mean():>+9.3f}"
              f"{g['l1_share'].mean():>10.1f}{g['deep_share'].mean():>11.1f}"
              f"{g['off_share'].mean():>11.1f}{g['depth'].mean():>9.3f}"
              f"{g['half_sp'].mean():>9.3f}")
    print()
    for col, lbl in (("l1_share", "L1 占比"), ("deep_share", "深档占比"),
                     ("off_share", "盘外占比"), ("depth", "深度比"),
                     ("half_sp", "成交时半价差")):
        v = agg[[col, "edge"]].dropna()
        if len(v) < 5:
            continue
        rr = float(np.corrcoef(v[col], v["edge"])[0, 1])
        print(f"  {lbl:<14}r = {rr:>+7.3f}"
              f"   {'★' if abs(rr) > 0.5 else '·' if abs(rr) > 0.25 else ' '}")

    # ---------------- Q3 库存策略 ----------------
    print("\n" + "-" * 112)
    print("  Q3 库存策略: 头寸是否驱动后续报价方向?")
    print("-" * 112)
    d = d.sort_values(["maker", "ts"])
    signed = np.where(d["side"] == "A", 1.0, -1.0) * d["ntl"].to_numpy(dtype=float)
    d["signed"] = signed
    d["inv_before"] = d.groupby("maker")["signed"].cumsum() - d["signed"]
    d["reducing"] = np.sign(d["inv_before"]) * (-np.sign(d["signed"])) > 0
    big = d[d["maker"].isin(agg.index)]
    print(f"  样本 {len(big):,} 笔 | 整体「减仓方向」占比 {big['reducing'].mean() * 100:.1f}%"
          f" (50% = 与头寸无关)")
    print()
    qs = big["inv_before"].abs().quantile([0.25, 0.5, 0.75]).to_numpy()
    print(f"  {'|头寸| 分位':<18}{'笔数':>10}{'减仓方向占比%':>15}")
    bounds = [0, qs[0], qs[1], qs[2], np.inf]
    labels = ["Q1 (最小)", "Q2", "Q3", "Q4 (最大)"]
    for i, lbl in enumerate(labels):
        m = (big["inv_before"].abs() > bounds[i]) & (big["inv_before"].abs() <= bounds[i + 1])
        g = big[m]
        if len(g) == 0:
            continue
        print(f"  {lbl:<18}{len(g):>10,}{g['reducing'].mean() * 100:>15.1f}")
    print("\n  读法: 若占比随 |头寸| 上升 → 存在**库存倾斜** (头寸越大越倾向报反方向)")

    # ---------------- Q4 报价节拍 ----------------
    print("\n" + "-" * 112)
    print("  Q4 报价节拍: 同一做市商相邻成交的时间间隔")
    print("-" * 112)
    d["gap_ms"] = d.groupby("maker")["ts"].diff()
    g = d[d["maker"].isin(agg.index)]["gap_ms"].dropna()
    if len(g):
        print(f"  n={len(g):,} | P10 {np.percentile(g, 10):>10,.0f}ms | "
              f"P50 {np.percentile(g, 50):>10,.0f}ms | "
              f"P90 {np.percentile(g, 90):>10,.0f}ms")
        print(f"  → 中位 {np.percentile(g, 50) / 1000:.1f} 秒一次成交; "
              f"这是**成交**节拍, 不是挂单节拍 (挂单比成交频繁得多)")

    print("\n" + "=" * 112)
    print("  边界声明")
    print("=" * 112)
    print("  · 我们**看不到挂单** —— 只有成交。所有推断都是「报价的投影」, 不是报价本身")
    print("  · 盘外成交占比高时, 档位匹配会失真 (盘口可能已移动, 或挂在 5 档之外)")
    print("  · L2 陈旧中位 2.7s, 但它是**变化触发** —— 陈旧期内盘口未变, 故匹配有效")
    print("=" * 112)
    return 0


if __name__ == "__main__":
    sys.exit(main())
