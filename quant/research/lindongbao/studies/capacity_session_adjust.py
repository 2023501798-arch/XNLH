#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 容量时段修正 (capacity_session_adjust)
================================================
**解决 §二·J 的口径缺陷**：L2 快照采在 13:2x–13:38 UTC（美股开盘前后 = 深度最好的时段），
而现役实盘成交密集在 **05Z–12Z（美股盘前/欧洲时段）**。
⇒ 容量表是**乐观上界**，必须修正。

**方法**（不需要等下一个时段，用现成数据外推）：
    L2 盘口深度 ∝ 该时段成交额（同一标的、同一市场结构的一阶近似）
    → 用 `hyperliquid_1h.db.ohlcv_1h` 算**每小时的成交额分布** w_h
    → 用实盘 `trading_log.db.trades` 取出**现役实际交易的小时集合** H
    → **倍率 = (Σ_{h∈H} w_h / |H|) ÷ w_snapshot_hour**
    → 用倍率缩放单笔上限与账户上限

**顺带量化**：24H 成交额排序 vs L2 深度排序的 Spearman ——
    验证"成交额门禁 ≠ 深度门禁"到底有多严重。

用法:
  python quant/research/lindongbao/studies/capacity_session_adjust.py
  python quant/research/lindongbao/studies/capacity_session_adjust.py --snap-hour 13
"""
import argparse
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

HL_DB = _QUANT_DIR / "data" / "hyperliquid_1h.db"
LOG_DB = _QUANT_DIR / "data" / "trading_log.db"


def hl_hour_profile(db):
    """每标的的 1H 成交额 → 全池按 UTC 小时的成交额分布 w_h (归一化)"""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    df = pd.read_sql("SELECT symbol, ts, close, volume FROM ohlcv_1h", con)
    con.close()
    df["ts"] = pd.to_datetime(df["ts"], errors="coerce", utc=True)
    df = df.dropna(subset=["ts"])
    df["notional"] = pd.to_numeric(df["close"], errors="coerce") * \
        pd.to_numeric(df["volume"], errors="coerce")
    df = df.dropna(subset=["notional"])
    df = df[df["notional"] > 0]
    df["hour"] = df["ts"].dt.hour
    tot = df.groupby("hour")["notional"].sum()
    w = tot / tot.sum()
    # 每标的的 24H 成交额 (用于"成交额 vs 深度"对照)
    per_sym = (df.groupby("symbol")["notional"].sum()
               .rename("notional_all").reset_index())
    per_sym["base"] = per_sym["symbol"].astype(str).str.split("-").str[-1].str.upper()
    return w, per_sym, df


def live_hours(db, min_trades=3):
    """现役实盘成交的小时集合 (过滤偶发)"""
    if not db.exists():
        return set(), {}
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        df = pd.read_sql("SELECT ts FROM trades", con)
    except Exception:
        con.close()
        return set(), {}
    con.close()
    s = pd.to_datetime(df["ts"], errors="coerce", utc=True).dropna()
    h = s.dt.hour.value_counts().sort_index()
    keep = set(int(x) for x in h[h >= min_trades].index)
    return keep, {int(k): int(v) for k, v in h.items()}


def main():
    ap = argparse.ArgumentParser(description="容量时段修正")
    ap.add_argument("--l2", default="data/l2_capacity_postclose.json")
    ap.add_argument("--snap-hour", type=int, default=-1,
                    help="快照所在 UTC 小时 (默认自动从快照时间戳取)")
    ap.add_argument("--min-trades", type=int, default=3)
    args = ap.parse_args()

    lp = _HERE / args.l2 if not Path(args.l2).is_absolute() else Path(args.l2)
    snap = json.loads(lp.read_text(encoding="utf-8"))
    l2 = pd.DataFrame(snap["rows"])
    l2["base"] = l2["sym"].astype(str).str.split("-").str[-1].str.upper()
    k = float(snap.get("k_account", 2.5))

    ts = pd.Timestamp(snap["snapshot_utc"])
    sh = args.snap_hour if args.snap_hour >= 0 else int(ts.hour)

    w, per_sym, raw = hl_hour_profile(HL_DB)
    hset, hcount = live_hours(LOG_DB, args.min_trades)

    print("=" * 100)
    print("凛冬堡 · 容量时段修正")
    print("=" * 100)
    print(f"  L2 快照 : {snap['snapshot_utc']}  ({len(l2)} 标的)")
    print(f"  成交额源: hyperliquid_1h.db.ohlcv_1h  ({len(raw):,} 根 1H)")
    print(f"  实盘小时: trading_log.db.trades  ({sum(hcount.values())} 笔)")

    print("\n" + "=" * 100)
    print("【1】全池 1H 成交额的 UTC 小时分布 (占全天比)")
    print("=" * 100)
    for hh in range(24):
        v = float(w.get(hh, 0.0))
        bar = "█" * max(0, int(v / max(w.max(), 1e-9) * 40))
        marks = []
        if hh in hset:
            marks.append("现役交易")
        if hh == sh:
            marks.append("★快照")
        if 13 <= hh < 20:
            marks.append("美盘")
        elif 20 <= hh:
            marks.append("美盘后")
        else:
            marks.append("盘前")
        print(f"   {hh:02d}Z {v * 100:>5.2f}% {bar:<40} {' / '.join(marks)}")

    # ---- 倍率 ----
    w_prod = float(sum(w.get(h, 0.0) for h in hset)) / max(len(hset), 1)
    w_snap = float(w.get(sh, 0.0))
    ratio = (w_prod / w_snap) if w_snap > 0 else float("nan")

    print("\n" + "=" * 100)
    print("【2】时段倍率")
    print("=" * 100)
    print(f"  现役交易小时集合 H = {sorted(hset)}  (|H| = {len(hset)})")
    print(f"  H 内平均小时成交额占比 : {w_prod * 100:.2f}%")
    print(f"  快照小时 {sh:02d}Z 占比      : {w_snap * 100:.2f}%")
    print(f"  ⭐ 倍率 (生产 / 快照)     : **{ratio:.3f}×**")
    print(f"     ⇒ 快照容量需 **× {ratio:.3f}** 才是现役真实口径" if ratio < 1
          else f"     ⇒ 快照容量偏保守, 现役时段更好 (× {ratio:.3f})")

    v = l2["s15"].dropna()
    v = v[v > 0].sort_values()
    print("\n" + "=" * 100)
    print(f"【3】容量表修正  (快照 × {ratio:.3f})")
    print("=" * 100)
    print(f"  {'分位':<8}{'快照 单笔':>14}{'修正 单笔':>14}{'快照 账户':>14}{'修正 账户':>14}")
    print("  " + "-" * 66)
    for p in (0.25, 0.50, 0.75, 0.90, 1.00):
        x = float(v.quantile(p))
        print(f"  P{p * 100:>3.0f}   {x:>14,.0f}{x * ratio:>14,.0f}"
              f"{x * k:>14,.0f}{x * ratio * k:>14,.0f}")
    for thr in (10_000, 50_000):
        n0 = int((v >= thr).sum())
        need = thr / ratio if ratio > 0 else float("inf")
        n1 = int((v >= need).sum())
        print(f"\n  单笔 ${thr:,} 的标的数: 快照 {n0} → **修正后 {n1}**"
              f"  (需快照 ≥ ${need:,.0f})")

    # ---- 成交额 vs 深度 ----
    m = l2.merge(per_sym, on="base", how="inner")
    m = m[m["s15"].notna() & (m["s15"] > 0)]
    if len(m) >= 10:
        rho = float(m["notional_all"].rank().corr(m["s15"].rank()))
        print("\n" + "=" * 100)
        print("【4】成交额门禁能不能代替深度门禁?")
        print("=" * 100)
        print(f"  Spearman( 全期成交额 rank , L2 单笔上限 rank ) = **{rho:+.3f}**  (n={len(m)})")
        print("  读法: ρ→1 表示成交额能代理深度 (那就不必采 L2); "
              "ρ 明显 <0.8 表示**必须直接采 L2**")
        top = m.nlargest(8, "notional_all")[["sym", "notional_all", "s15"]]
        print("\n  成交额最大的 8 个标的的 L2 容量:")
        for _, r in top.iterrows():
            print(f"     {r['sym']:<12} 成交额 ${r['notional_all'] / 1e6:>10,.1f}M "
                  f"→ 单笔上限 ${r['s15']:>10,.0f}")
    print("=" * 100)
    return 0


if __name__ == "__main__":
    sys.exit(main())
