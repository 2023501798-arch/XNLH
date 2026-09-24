#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 容量 × alpha 权衡 (capacity_alpha_eval)
==================================================
**回答**：如果只允许选股器在"能承接大单"的标的里选，
        **容量能提到多少？alpha 又损失多少？**

背景（§二·J）：
  现役账户容量中位仅 ~$1.4 万（L2 深度约束），而底仓 ≥ $1M/单笔 → 差 2 个数量级。
  但"容量"是可买的：**缩小候选池到厚盘口标的** → 容量上升，代价可能是 alpha 下降。

数据：
  --l2 : hl_depth_capacity.py --out 落盘的 L2 快照 (s15 = 单笔上限 @1.5bp)
  alpha: universe.db.rolling_eval (30D) —— 生产口径的**每标的 v2.0 期望值/PF**
         （这是"选股器看到的 alpha"，不是我的代理）

用法:
  python quant/research/lindongbao/studies/capacity_alpha_eval.py
  python quant/research/lindongbao/studies/capacity_alpha_eval.py --l2 data/l2_capacity_postclose.json
"""
import argparse
import glob
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
_QUANT_DIR = _HERE.parents[2]
_PROJECT_DIR = _HERE.parents[3]
for _p in (str(_PROJECT_DIR), str(_QUANT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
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

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

UNIVERSE_DB = _QUANT_DIR / "universe" / "universe.db"


def load_l2(p):
    """读 L2 快照。`p` 可以是 glob —— **多快照时按标取中位**。

    ⚠️ 单快照不可用：小时内噪声 (max−min)/中位 达 **0.63**（P90 1.84），
       参见 `depth_volume_validate.py`。必须多快照取中位。
    """
    ps = sorted(glob.glob(str(p)))
    if not ps:
        ps = [str(p)]
    metas, frames = [], []
    for q in ps:
        try:
            d = json.loads(Path(q).read_text(encoding="utf-8"))
        except Exception:
            continue
        metas.append(d)
        frames.append(pd.DataFrame(d["rows"]))
    if not frames:
        return {}, pd.DataFrame()
    raw = pd.concat(frames, ignore_index=True)
    raw["base"] = raw["sym"].astype(str).str.split("-").str[-1].str.upper()
    n_snap = len(metas)
    agg = raw.groupby("base").agg(
        s15=("s15", "median"), spread_bps=("spread_bps", "median"),
        dep5=("dep5", "median"), n_snap=("s15", "size")).reset_index()
    agg["sym"] = agg["base"]
    meta = dict(metas[-1])
    meta["n_snapshots"] = n_snap
    meta["snapshot_utc"] = f"{metas[0].get('snapshot_utc')} → {metas[-1].get('snapshot_utc')}"
    meta["note"] = f"**{n_snap} 个快照的逐标的中位**" if n_snap > 1 else \
        "⚠️ 单快照 —— 小时内噪声达 ±63%, 数字不可用"
    agg["acct_cap"] = agg["s15"].fillna(0) * float(meta.get("k_account", 2.5))
    return meta, agg


def load_alpha(db):
    """每标的的**最新一条** 30D 评估。

    ⚠️ 不能用 `eval_date = MAX(eval_date)` —— 最新评估日只跑了生产池那 5 个,
       会得到 5 行。必须**按标的取各自的最新行**。
    """
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    df = pd.read_sql(
        "SELECT r.symbol, r.eval_date, r.trades, r.pf, r.expectancy, "
        "       r.win_rate, r.total_return "
        "FROM rolling_eval r "
        "WHERE r.window='30D' AND r.eval_date = ("
        "    SELECT MAX(r2.eval_date) FROM rolling_eval r2 "
        "    WHERE r2.symbol = r.symbol AND r2.window='30D')", con)
    last = con.execute("SELECT MAX(eval_date) FROM rolling_eval").fetchone()[0]
    con.close()
    df["base"] = df["symbol"].astype(str).str.split("-").str[-1].str.upper()
    return last, df


def main():
    ap = argparse.ArgumentParser(description="容量 × alpha 权衡")
    ap.add_argument("--l2", default="data/l2_capacity_postclose.json")
    ap.add_argument("--db", default=str(UNIVERSE_DB))
    ap.add_argument("--slip-budget", type=float, default=1.5)
    ap.add_argument("--ratio", type=float, default=1.0,
                    help="时段修正倍率 (capacity_session_adjust.py 输出)。"
                         "填 0.559 后, 门槛按**现役真实时段口径**解释")
    args = ap.parse_args()

    lp = _HERE / args.l2 if not Path(args.l2).is_absolute() else Path(args.l2)
    if not glob.glob(str(lp)) and not lp.exists():
        print(f"❌ L2 快照不存在: {lp}\n"
              f"  先跑 hl_depth_capacity.py --all-from-db --out {args.l2}\n"
              f"  或 l2_session_sampler.py --every-min 30 --until-hour 20")
        return 1
    meta, l2 = load_l2(lp)
    alpha_date, al = load_alpha(Path(args.db))

    m = l2.merge(al, on="base", how="inner", suffixes=("_l2", "_a"))
    print("=" * 100)
    print("凛冬堡 · 容量 × alpha 权衡")
    print("=" * 100)
    print(f"  L2 快照: {meta.get('snapshot_utc', '?')}  ({len(l2)} 标的)")
    print(f"  ⚠️ {meta.get('note', '')}")
    print(f"  alpha 源: universe.db rolling_eval 30D @ {alpha_date}  ({len(al)} 标的)")
    print(f"  匹配成功: {len(m)}/{len(l2)}   单笔滑点预算 {args.slip_budget}bp")

    if m.empty:
        print("无匹配, 退出")
        return 1
    m = m[m["trades"].fillna(0) > 0].copy()

    # ---------- 【1】容量分层 × alpha ----------
    edges = [(0, 2_000), (2_000, 10_000), (10_000, 50_000),
             (50_000, 200_000), (200_000, float("inf"))]
    lbls = ["< $2k", "$2k-10k", "$10k-50k", "$50k-200k", "> $200k"]
    m["cap_layer"] = pd.cut(m["s15"].fillna(0), bins=[e[0] for e in edges] + [edges[-1][1]],
                            labels=lbls, include_lowest=True)
    print("\n" + "=" * 100)
    print("【1】容量分层 × alpha  (alpha = 生产口径 30D 每笔期望)")
    print("=" * 100)
    print(f"  {'容量层':<12}{'标的':>5}{'期望中位':>11}{'PF中位':>9}{'胜率中位':>9}"
          f"{'账户容量中位':>14}{'总成交笔':>10}")
    print("  " + "-" * 92)
    for k in lbls:
        s = m[m["cap_layer"] == k]
        if s.empty:
            continue
        print(f"  {k:<12}{len(s):>5}{s['expectancy'].median():>+11.2f}"
              f"{s['pf'].median():>9.2f}{s['win_rate'].median():>8.1f}%"
              f"{s['acct_cap'].median():>14,.0f}{int(s['trades'].sum()):>10,}")
    print(f"  {'全池':<12}{len(m):>5}{m['expectancy'].median():>+11.2f}"
          f"{m['pf'].median():>9.2f}{m['win_rate'].median():>8.1f}%"
          f"{m['acct_cap'].median():>14,.0f}{int(m['trades'].sum()):>10,}")

    # ---------- 【2】是否存在 trade-off ----------
    def spearman(a, b):
        a = pd.Series(a).rank()
        b = pd.Series(b).rank()
        return float(a.corr(b))

    rho_s = spearman(m["s15"].fillna(0), m["expectancy"])
    rho_p = spearman(m["s15"].fillna(0), m["pf"])
    print("\n" + "=" * 100)
    print("【2】容量与 alpha 是否冲突? (Spearman 秩相关)")
    print("=" * 100)
    print(f"  容量 vs 期望: {rho_s:+.3f}   容量 vs PF: {rho_p:+.3f}")
    print(f"  读法: |ρ| < 0.15 → 基本无关（**加深度门禁几乎是免费的**）")
    print(f"        ρ < −0.15  → 存在真实权衡（厚盘口标的 alpha 更差）")

    # ---------- 【3】容量门槛扫描 ----------
    print("\n" + "=" * 100)
    print("【3】容量门槛扫描 —— 只允许容量 ≥ T 的标的进入选股池")
    print("=" * 100)
    print(f"  {'门槛T(真实)':>12}{'账户容量':>12}{'剩余标的':>9}{'占比':>8}"
          f"{'期望中位':>11}{'PF中位':>9}{'该池木桶容量':>14}")
    print("  " + "-" * 92)
    rows_out = []
    k = float(meta.get("k_account", 2.5))
    for T in (0, 1_000, 2_000, 5_000, 10_000, 25_000, 50_000, 100_000):
        thr_eff = T / args.ratio          # 真实口径 → 快照口径
        s = m[m["s15"].fillna(0) >= thr_eff] if T > 0 else m
        if s.empty:
            continue
        rows_out.append((T, len(s), s["expectancy"].median(), s["pf"].median()))
        print(f"  {T:>12,}{T * k:>12,.0f}{len(s):>9}{len(s) / len(m):>8.0%}"
              f"{s['expectancy'].median():>+11.2f}{s['pf'].median():>9.2f}"
              f"{T * k:>14,.0f}")
    if args.ratio != 1.0:
        print(f"\n  ⚙️ 已按时段修正倍率 {args.ratio:.3f}× 换算"
              f"（门槛 T 是**现役真实交易时段**的口径；内部按 T/{args.ratio:.3f} 匹配快照值）")
    print("\n  ⭐ 关键读法: 门槛 T 越高 → 账户容量 = T×2.5 越大, 但**池子越窄**。")
    print("     '剩余标的' 就是这个门槛下选股器还能挑的标的数 (生产池需 5 个)。")

    # ---------- 【4】判定 ----------
    base = m["expectancy"].median()
    print("\n" + "=" * 100)
    print("【4】判定 —— 逐档看代价 (口径: 真实时段, 门槛 T)")
    print("=" * 100)
    print(f"  {'门槛T':>10}{'账户容量':>12}{'池子':>7}{'期望中位':>11}{'vs全池':>10}{'判定':>10}")
    print("  " + "-" * 74)
    for T in (2_000, 5_000, 10_000, 25_000, 50_000):
        s = m[m["s15"].fillna(0) >= T / args.ratio]
        if s.empty:
            continue
        d = s["expectancy"].median() - base
        if len(s) < 5:
            verdict = "❌ 池不够"
        elif abs(d) < 0.15:
            verdict = "✅ 免费"
        elif d < 0:
            verdict = "⚠️ 有代价"
        else:
            verdict = "✅ 双赢"
        print(f"  {T:>10,}{T * k:>12,.0f}{len(s):>7}{s['expectancy'].median():>+11.2f}"
              f"{d:>+10.2f}{verdict:>10}")
    n5 = int((m["s15"].fillna(0) >= 50_000 / args.ratio).sum())
    print("\n  ⭐ 建议档: 取「✅ 免费」里门槛最高的那档 —— 容量免费提升, alpha 不变。")
    print(f"\n  ⚠️ 边界: 快照为**单时点** L2 (已按 {args.ratio:.3f}× 时段修正); "
          f"且是**单笔**约束(不含周转)。")
    print(f"     需 5 个标的才能建池 ⇒ 门槛必须留 ≥5 个标的 (当前 $50k 档剩 {n5} 个)。")
    print("=" * 100)
    return 0


if __name__ == "__main__":
    sys.exit(main())
