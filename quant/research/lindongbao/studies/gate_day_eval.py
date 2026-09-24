#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 门禁停手日表现评估 (gate_day_eval)
============================================
**问题**: 候选因子在「面包度门禁停手日」(Gate ON) 的日均收益是多少?
         现役被拦住的那些天, 这个因子能不能自然补上?

口径 (与最终方案一致):
    hold=1 / cap=1 / 门槛 0.85 / HL 极限费率 0.2 bp/笔
    门禁状态 = alpha_os.db 生产同源状态机
    (不能用 hyperliquid_1h.db 算门禁 — 见 README 口径坑 1)

对照: 现役(同 hold) + 全样本基准 + 置换检验(随机抽同样天数能否复制)

用法:
  python quant/research/lindongbao/studies/gate_day_eval.py
  python quant/research/lindongbao/studies/gate_day_eval.py --hold 3
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
_RESEARCH = _HERE.parents[1]
_QUANT_DIR = _RESEARCH.parent
for _p in [str(_QUANT_DIR), str(_RESEARCH), str(_HERE)]:
    if _p in sys.path:
        sys.path.remove(_p)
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

from factor_five_gate import (                                  # noqa: E402
    build_panel, trades_from_panel, make_idx, register_variants, FEE_HL,
)
from thresh_scan import load_data_auto                          # noqa: E402
from regime_profiler import load_breadth_state                  # noqa: E402
from standby_eval import incumb_trades                          # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FACTORS = [("reversal_12h", "reversal_12h"),
           ("range_pos_24", "range_pos_24"),
           ("ema_dist_24_rev", "ema_dist_24_rev")]


def main():
    ap = argparse.ArgumentParser(description="门禁停手日 (Gate ON) 表现评估")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--breadth-db", default=str(_QUANT_DIR / "data" / "alpha_os.db"))
    ap.add_argument("--hold", type=int, default=1)
    ap.add_argument("--cap", type=int, default=1)
    ap.add_argument("--rk-thresh", type=float, default=0.85)
    ap.add_argument("--min-bars", type=int, default=2000)
    ap.add_argument("--iters", type=int, default=5000)
    args = ap.parse_args()

    register_variants()
    data = load_data_auto(args.db, args.min_bars)
    idx = make_idx(data)

    print("=" * 104)
    print("凛冬堡 · 门禁停手日 (Gate ON) 候选因子表现")
    print("=" * 104)
    print(f"  行情: {Path(args.db).name} ({len(data)} 标的) | "
          f"配置 hold={args.hold} cap={args.cap} 门槛={args.rk_thresh} | "
          f"费率 {FEE_HL} bp/笔")

    series = {}
    for label, reg in FACTORS:
        try:
            p = build_panel(reg, data, args.hold)
        except Exception:
            continue
        if p.empty:
            continue
        bt = trades_from_panel(p, data, idx, args.hold, args.cap, FEE_HL,
                               rk_thresh=args.rk_thresh)
        if not bt.empty:
            series[label] = bt.groupby("date")["ret"].mean() * 1e4

    it = incumb_trades(data, args.hold)
    if not it.empty:
        it["date"] = pd.to_datetime(it["date"]).dt.normalize()
        series[f"现役(hold={args.hold})"] = it.groupby("date")["ret"].mean() * 1e4

    if "reversal_12h" in series and "range_pos_24" in series:
        c = series["reversal_12h"].index.intersection(series["range_pos_24"].index)
        series["组合(12h+24h)"] = (series["reversal_12h"][c]
                                   + series["range_pos_24"][c]) / 2.0

    all_days = sorted(set().union(*[set(s.index) for s in series.values()]))
    gate_df, _ = load_breadth_state(args.breadth_db, all_days)
    gm = dict(zip(pd.to_datetime(gate_df["date"]).dt.normalize(), gate_df["gate"]))
    on_days = [d for d in all_days if gm.get(pd.Timestamp(d)) == "ON"]
    off_days = [d for d in all_days if gm.get(pd.Timestamp(d)) != "ON"]
    print(f"  面包度源: {Path(args.breadth_db).name} (生产同源) | "
          f"Gate ON {len(on_days)} 天 / 全样本 {len(all_days)} 天 "
          f"({len(on_days) / max(len(all_days), 1):.1%})")

    print("\n" + "=" * 104)
    print("【1】Gate ON (现役停手) 日的日均收益")
    print("=" * 104)
    print(f"  {'因子':<20} {'ON天数':>6} {'ON日均bp':>10} {'ON合计bp':>10} "
          f"{'OFF日均':>9} {'全样本日均':>10} {'倍数':>7} {'置换p':>8}  判定")
    print("  " + "-" * 98)
    rng = np.random.default_rng(20260913)
    for label, s in series.items():
        onv = s.reindex(on_days).dropna()
        offv = s.reindex(off_days).dropna()
        if len(onv) < 3:
            continue
        arr = s.values
        obs = float(onv.mean())
        null = np.array([arr[rng.choice(len(arr), len(onv), replace=False)].mean()
                         for _ in range(args.iters)])
        pv = float((null >= obs).mean())
        base = float(s.mean())
        ratio = obs / base if abs(base) > 1e-9 else float("nan")
        flag = "✅" if pv < 0.05 else ("⚠" if pv < 0.20 else "❌")
        note = ("显著更好" if pv < 0.05
                else "偏强但不足" if pv < 0.20 else "与随机日无异")
        print(f"  {label:<20} {len(onv):>6} {obs:>+10.2f} {onv.sum():>+10.1f} "
              f"{offv.mean():>+9.2f} {base:>+10.2f} {ratio:>7.2f} "
              f"{pv:>8.4f} {flag}{note}")

    print("\n" + "=" * 104)
    print(f"【2】逐日明细 (组合) — 这 {len(on_days)} 天现役收益 = 0, "
          f"组合的每一分都是纯增量")
    print("=" * 104)
    key = "组合(12h+24h)"
    if key in series:
        s = series[key]
        s12 = series.get("reversal_12h")
        srp = series.get("range_pos_24")
        sinc = series.get(f"现役(hold={args.hold})")
        print(f"  {'日期':<12} {'星期':<5} {'组合':>9} {'reversal_12h':>13} "
              f"{'range_pos_24':>13} {'现役若交易':>11}")
        print("  " + "-" * 74)
        for d in on_days:
            dn = pd.Timestamp(d)
            v = s.get(d, float("nan"))
            v12 = s12.get(d, float("nan")) if s12 is not None else float("nan")
            vrp = srp.get(d, float("nan")) if srp is not None else float("nan")
            vinc = sinc.get(d, float("nan")) if sinc is not None else float("nan")
            print(f"  {str(dn.date()):<12} {dn.strftime('%a'):<5} {v:>+9.2f} "
                  f"{v12:>+13.2f} {vrp:>+13.2f} {vinc:>+11.2f}")
        onv = s.reindex(on_days).dropna()
        t12 = s12.reindex(on_days).dropna().sum() if s12 is not None else float("nan")
        trp = srp.reindex(on_days).dropna().sum() if srp is not None else float("nan")
        tic = sinc.reindex(on_days).dropna().sum() if sinc is not None else float("nan")
        print("  " + "-" * 74)
        print(f"  {'合计':<12} {'':<5} {onv.sum():>+9.1f} {t12:>+13.1f} "
              f"{trp:>+13.1f} {tic:>+11.1f}")
        print(f"  正收益天数 {int((onv > 0).sum())}/{len(onv)} | "
              f"最大单日 {onv.max():>+.2f} | 最小 {onv.min():>+.2f}")

    print("\n" + "=" * 104)
    print("判读")
    print("=" * 104)
    print(f"  置换 p = 从该因子全样本里随机抽同样天数(重复 {args.iters} 次), "
          f"得到 ≥ 观测值的概率")
    print("  p<0.05 ✅ 门禁日显著更好 | p<0.20 ⚠ 偏强但样本不足 | 否则 ❌ 与随机日无异")
    print("  参照: 现役在这 15 天若照常交易是亏的(停手本身有价值); 备用因子的正收益是纯增量")
    return 0


if __name__ == "__main__":
    sys.exit(main())
