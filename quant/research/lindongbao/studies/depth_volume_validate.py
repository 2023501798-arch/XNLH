#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 验证「L2 深度 ∝ 成交额」假设 (depth_volume_validate)
==============================================================
**为什么必须验**：§二·J 的时段修正（0.559×）**完全建立在**这条假设上 ——
    L2 快照采在 13:38Z（厚时段），用"成交额占比之比"外推到现役交易时段。
    若"深度与成交额同比例变化"不成立 ⇒ 整张修正容量表作废。

**怎么验**（逐标的面板，不是聚合）：
    对每个标的 i 与每个采样小时 h：
        x = log( w_h )              w_h = 该标的在该 UTC 小时的历史成交额占比
        y = log( depth_{i,h} )      depth = L2 单笔上限 (链上快照)
    回归 y ~ a + b·x ；**b ≈ 1 ⇒ 假设成立**；b 明显 ≠ 1 ⇒ 必须实测取代外推。

用法:
  python quant/research/lindongbao/studies/depth_volume_validate.py
  python quant/research/lindongbao/studies/depth_volume_validate.py --glob "data/l2_sessions/*.json"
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
_QUANT_DIR = _HERE.parents[2]
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HL_DB = _QUANT_DIR / "data" / "hyperliquid_1h.db"


def hour_volume_share(db):
    """按标的 × UTC 小时 的历史成交额占比 w_{i,h} (该小时 / 全天)"""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    df = pd.read_sql("SELECT symbol, ts, close, volume FROM ohlcv_1h", con)
    con.close()
    df["ts"] = pd.to_datetime(df["ts"], errors="coerce", utc=True)
    df = df.dropna(subset=["ts"])
    df["notional"] = pd.to_numeric(df["close"], errors="coerce") * \
        pd.to_numeric(df["volume"], errors="coerce")
    df = df[(df["notional"] > 0) & df["notional"].notna()]
    df["base"] = df["symbol"].astype(str).str.split("-").str[-1].str.upper()
    df["hour"] = df["ts"].dt.hour
    tot = df.groupby("base")["notional"].sum().rename("tot")
    per = df.groupby(["base", "hour"])["notional"].sum().rename("sub").reset_index()
    per = per.merge(tot, on="base")
    per["w"] = per["sub"] / per["tot"]
    return per[["base", "hour", "w"]], df


def load_snaps(pat):
    rows = []
    for p in sorted(glob.glob(str(_HERE / pat))):
        try:
            d = json.loads(Path(p).read_text(encoding="utf-8"))
        except Exception:
            continue
        ts = pd.Timestamp(d["snapshot_utc"])
        for r in d["rows"]:
            if not r.get("s15"):
                continue
            rows.append(dict(
                snap=Path(p).name, ts=ts, hour=int(ts.hour),
                base=str(r["sym"]).split("-")[-1].upper(),
                s15=float(r["s15"]), spread=float(r.get("spread_bps") or 0),
                dep5=float(r.get("dep5") or 0)))
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(description="验证 深度 ∝ 成交额")
    ap.add_argument("--glob", default="data/l2_sessions/*.json")
    ap.add_argument("--extra", default="data/l2_capacity_postclose.json")
    args = ap.parse_args()

    snap = load_snaps(args.glob)
    ex = _HERE / args.extra
    if ex.exists():
        snap = pd.concat([snap, load_snaps(args.extra)], ignore_index=True)

    print("=" * 100)
    print("验证「L2 深度 ∝ 成交额」假设")
    print("=" * 100)
    if snap.empty:
        print("  无快照数据 — 先在美股时段跑 l2_session_sampler.py")
        return 1

    print("  采样点:")
    for h, g in snap.groupby("hour"):
        ts = g["ts"].min()
        print(f"    {h:02d}Z  {g['snap'].nunique()} 个快照 / {len(g)} 条  "
              f"(中位单笔上限 ${g['s15'].median():,.0f})")

    w, _ = hour_volume_share(HL_DB)
    m = snap.merge(w, on=["base", "hour"], how="inner")
    m = m[(m["s15"] > 0) & (m["w"] > 0)]
    if m.empty:
        print("  无匹配样本")
        return 1

    # 同一 (标的,小时) 多次采样 → 取中位, 降噪
    g = m.groupby(["base", "hour"]).agg(s15=("s15", "median"), w=("w", "median")).reset_index()
    g["lx"] = np.log(g["w"])
    g["ly"] = np.log(g["s15"])

    print("\n" + "=" * 100)
    print("【1】逐标的面板回归  log(深度) ~ a + b·log(成交额占比)")
    print("=" * 100)
    n_h = g["hour"].nunique()
    if n_h < 2:
        print(f"  ⚠️ 目前只有 {n_h} 个 UTC 小时, 无法跨时段回归。")
        print("     → 需 l2_session_sampler.py 累积多个小时 (正在后台跑, 到 20Z 止)")
    else:
        b, a = np.polyfit(g["lx"], g["ly"], 1)
        pred = a + b * g["lx"]
        ss_res = float(((g["ly"] - pred) ** 2).sum())
        ss_tot = float(((g["ly"] - g["ly"].mean()) ** 2).sum())
        r2 = 1 - ss_res / max(ss_tot, 1e-12)
        rho = float(g["lx"].rank().corr(g["ly"].rank()))
        print(f"  样本: {len(g)} 个 (标的×小时) | 小时数 {n_h} | 标的数 {g['base'].nunique()}")
        print(f"  斜率 b = **{b:+.3f}**   (假设预测 b = +1.000)")
        print(f"  截距 a = {a:+.3f} | R² = {r2:.3f} | Spearman = {rho:+.3f}")
        print(f"\n  判定:")
        if abs(b - 1.0) < 0.35:
            print(f"    ✅ b≈1 → 「深度 ∝ 成交额」成立 ⇒ 0.559× 外推**可用**")
        elif 0 < b < 1:
            print(f"    ⚠️ 0 < b < 1 → 深度对成交额**次线性** ⇒ 0.559× **低估了盘前容量**"
                  f"（真实倍率应更高, 即修正没那么狠）")
        elif b > 1:
            print(f"    ⚠️ b > 1 → 超线性 ⇒ 0.559× **高估了盘前容量**（修正还该更狠）")
        else:
            print(f"    ❌ b ≤ 0 → 假设**不成立** ⇒ 必须实测取代外推")

    # 聚合层对照
    print("\n" + "=" * 100)
    print("【2】聚合层对照 (便于直觉)")
    print("=" * 100)
    agg = g.groupby("hour").agg(depth=("s15", "median"), w=("w", "median"),
                               n=("s15", "size")).reset_index()
    base_h = float(agg["w"].max())
    base_d = float(agg["depth"].max())
    print(f"  {'小时':>5}{'成交额占比':>12}{'相对占比':>10}{'深度中位':>14}{'相对深度':>10}{'偏差':>9}")
    for _, r in agg.sort_values("hour").iterrows():
        rw = r["w"] / base_h
        rd = r["depth"] / base_d
        print(f"  {int(r['hour']):>4}Z{r['w'] * 100:>11.2f}%{rw:>10.3f}"
              f"{r['depth']:>14,.0f}{rd:>10.3f}{rd / max(rw, 1e-9):>9.2f}")
    print("\n  读法: '偏差' ≈ 1 → 深度与成交额同步; 系统性 <1 或 >1 → 假设有偏。")

    # ---------- 【3】小时内噪声 (决定需要多少样本) ----------
    print("\n" + "=" * 100)
    print("【3】小时内噪声 —— 单快照有多不可靠")
    print("=" * 100)
    cnt = snap.groupby("hour")["snap"].nunique()
    multi = [h for h in cnt.index if cnt[h] >= 2]
    if not multi:
        print("  ⚠️ 每个小时目前只有 1 个快照 ⇒ 无法估计噪声。")
        print("     → `l2_session_sampler.py --every-min 30` 累积 2~3 个/小时后可估。")
        print("     ⚠️ 在此之前, 任何基于**单快照**的容量数字都应视为 ±50% 量级。")
    else:
        d = (snap[snap["hour"].isin(multi)]
             .groupby(["base", "hour"])["s15"]
             .agg(["median", "min", "max", "size"]))
        d = d[d["size"] >= 2]
        rel = ((d["max"] - d["min"]) / d["median"].replace(0, np.nan)).dropna()
        print(f"  有重复采样的小时: {sorted(multi)} | 可估标的数 {len(rel)}")
        print(f"  同小时内 (max−min)/中位 : 中位 {rel.median():.2f} | "
              f"P75 {rel.quantile(.75):.2f} | P90 {rel.quantile(.90):.2f}")
        print("  读法: 该比值 ~1 意味着单快照的容量数字有 **±100%** 的抖动 ⇒")
        print("        必须多快照取中位, 否则门槛扫描的台阶是噪声。")
    print("=" * 100)
    print("=" * 100)
    return 0


if __name__ == "__main__":
    sys.exit(main())
