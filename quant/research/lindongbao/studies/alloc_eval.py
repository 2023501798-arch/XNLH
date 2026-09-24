#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 资金配比评估 (alloc_eval)
====================================
问题: **不再择时**。把一笔钱按比例分给「现役」与「新组合」两腿, 哪种配比最优?
      (择时路线已被证伪: 门禁 n=9 不显著 / 状态预测 31% / 亏损日=事后标签)

口径 (信号层面, 同一数据源 + 同一宇宙 + 同一日级单位):
    日收益 = 当日每笔平均净收益 (bp)
    组合  = reversal_12h + range_pos_24 等权
            (hold=1 / cap=1 / 门槛 0.85 / HL 费率 0.2 bp)
    现役  = dual_mode_1h 每日首信号 (hold=3, 往返成本 1.2 bp)

⚠ 现役侧是**裸信号代理**: 不含选股模块 / SLTP / 杠杆 → 绝对水平被低估。
  本表可读的是「**相关性 + 分散效应**」, 不是「最优权重就是 x%」。

用法:
  python quant/research/lindongbao/studies/alloc_eval.py
  python quant/research/lindongbao/studies/alloc_eval.py --db quant/data/alpha_os.db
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
from standby_eval import incumb_trades                          # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

COMBO = ["reversal_12h", "range_pos_24"]
WEIGHTS = [1.0, 0.8, 0.7, 0.5, 0.4, 0.3, 0.2, 0.0]


def stats(s):
    """日级序列的画像 (单位 bp)"""
    s = s.dropna()
    n = len(s)
    if n < 3:
        return None
    m, sd = float(s.mean()), float(s.std())
    # [R07] 净值曲线须含初始 1.0, 否则首日亏损不算进最大回撤
    eq = np.insert((1.0 + s.values / 1e4).cumprod(), 0, 1.0)
    dd = float((eq / np.maximum.accumulate(eq) - 1.0).min())
    return dict(days=n, mean=m, vol=sd,
                sharpe=m / (sd + 1e-12) * np.sqrt(252),
                mdd=dd, cum=float(eq[-1] - 1.0))


def line(label, r, w=None):
    if not r:
        return
    print(f"  {label:<22} {r['days']:>5} {r['mean']:>+9.2f} {r['vol']:>8.1f} "
          f"{r['sharpe']:>8.2f} {r['mdd']:>8.2%} {r['cum']:>+9.2%}")


def main():
    ap = argparse.ArgumentParser(description="现役 vs 组合 资金配比评估")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--hold-inc", type=int, default=3, help="现役代理持仓 bar 数")
    ap.add_argument("--hold-fac", type=int, default=1, help="组合持仓 bar 数")
    ap.add_argument("--cap", type=int, default=1, help="组合每 bar 开仓上限")
    ap.add_argument("--rk-thresh", type=float, default=0.85)
    ap.add_argument("--min-bars", type=int, default=2000)
    ap.add_argument("--inc-fee", type=float, default=1.2, help="现役往返成本 bp")
    ap.add_argument("--top-liquidity", type=int, default=0,
                    help="按成交额取 TopN 标的 (0=全池); 用于模拟生产的选股倾向")
    args = ap.parse_args()

    register_variants()
    data = load_data_auto(args.db, args.min_bars)
    liq_note = ""
    if args.top_liquidity > 0 and args.top_liquidity < len(data):
        liq = {}
        for sym, df in data.items():
            try:
                liq[sym] = float((df["close"] * df["volume"]).median())
            except Exception:
                continue
        keep = [s for s, _ in sorted(liq.items(), key=lambda kv: -kv[1])]
        keep = keep[:args.top_liquidity]
        data = {s: data[s] for s in keep}
        liq_note = f" | 流动性 Top{args.top_liquidity} (模拟选股倾向)"
    idx = make_idx(data)

    print("=" * 104)
    print("凛冬堡 · 资金配比评估: 现役 vs 新组合 (不择时, 只分配)")
    print("=" * 104)
    print(f"  数据: {Path(args.db).name} ({len(data)} 标的){liq_note} | "
          f"现役 hold={args.hold_inc} (费率 {args.inc_fee} bp) | "
          f"组合 hold={args.hold_fac} cap={args.cap} 门槛={args.rk_thresh} "
          f"(费率 {FEE_HL} bp)")

    # ── 现役 ──
    it = incumb_trades(data, args.hold_inc)
    if it.empty:
        print("  现役无成交, 退出")
        return 1
    it["date"] = pd.to_datetime(it["date"]).dt.normalize()
    inc_gross = it.groupby("date")["ret"].mean() * 1e4
    inc = inc_gross - args.inc_fee

    # ── 组合 (两因子等权) ──
    legs = {}
    for f in COMBO:
        p = build_panel(f, data, args.hold_fac)
        if p.empty:
            continue
        bt = trades_from_panel(p, data, idx, args.hold_fac, args.cap, FEE_HL,
                               rk_thresh=args.rk_thresh)
        if bt.empty:
            continue
        bt["date"] = pd.to_datetime(bt["date"]).dt.normalize()
        legs[f] = bt.groupby("date")["ret"].mean() * 1e4
    if not legs:
        print("  组合无成交, 退出")
        return 1
    all_days = sorted(set().union(*[set(s.index) for s in legs.values()]))
    combo = sum(s.reindex(all_days).fillna(0.0) for s in legs.values()) / len(legs)

    # ── 对齐 (共同区间, 未成交日 = 空仓 0) ──
    start = max(inc.index.min(), combo.index.min())
    end = min(inc.index.max(), combo.index.max())
    days = sorted(set(inc.index) | set(combo.index))
    days = [d for d in days if start <= d <= end]
    a = inc.reindex(days).fillna(0.0)
    b = combo.reindex(days).fillna(0.0)

    print("\n" + "=" * 104)
    print("【1】单腿画像 (日级, 单位 bp = 当日每笔平均净收益)")
    print("=" * 104)
    print(f"  {'策略':<22} {'天数':>5} {'日均bp':>9} {'波动bp':>8} {'年化Sharpe':>10} "
          f"{'MDD':>8} {'累计':>9}")
    print("  " + "-" * 94)
    line("现役(裸信号, gross)", stats(inc_gross - 0.0), )
    line(f"现役(净 {args.inc_fee}bp)", stats(a))
    for f in legs:
        line(f"  └ {f}", stats(legs[f].reindex(days).fillna(0.0)))
    line("组合(12h+24h)", stats(b))

    corr = float(np.corrcoef(a.values, b.values)[0, 1])
    print(f"\n  相关系数 corr(现役, 组合) = {corr:+.3f}")
    half_vol = 0.5 * (a.std() + b.std())
    mix50 = 0.5 * a + 0.5 * b
    print(f"  50/50 混合波动 {mix50.std():.1f} bp vs 两腿均值 {half_vol:.1f} bp "
          f"→ 分散降波 {(1 - mix50.std() / (half_vol + 1e-12)):.1%}")

    print("\n" + "=" * 104)
    print("【2】配比网格 (同一笔钱: 现役 w / 组合 1-w)")
    print("=" * 104)
    print(f"  {'现役w':>6} {'组合w':>6} {'日均bp':>9} {'波动bp':>8} {'年化Sharpe':>10} "
          f"{'MDD':>8} {'累计':>9}")
    print("  " + "-" * 94)
    best = None
    for w in WEIGHTS:
        mix = w * a + (1 - w) * b
        r = stats(mix)
        if not r:
            continue
        mark = ""
        if best is None or r["sharpe"] > best[1]:
            best = (w, r["sharpe"], r)
            mark = ""
        print(f"  {w:>6.0%} {1 - w:>6.0%} {r['mean']:>+9.2f} {r['vol']:>8.1f} "
              f"{r['sharpe']:>8.2f} {r['mdd']:>8.2%} {r['cum']:>+9.2%}")
    if best:
        print(f"\n  → 网格内 Sharpe 最优: 现役 {best[0]:.0%} / 组合 {1 - best[0]:.0%} "
              f"(Sharpe {best[1]:.2f})")

    print("\n" + "=" * 104)
    print("【3】分散效应: 逐日叠加曲线 (现役 100% + 组合 100%, 双份资金)")
    print("=" * 104)
    both = 0.5 * a + 0.5 * b
    for lbl, s in [("现役 100%", a), ("组合 100%", b), ("两腿各 100%", both)]:
        r = stats(s)
        line(lbl, r)

    print("\n" + "=" * 104)
    print("判读")
    print("=" * 104)
    print("  ⚠ 现役侧是裸信号代理(无选股/SLTP/杠杆), 绝对水平被低估;")
    print("    本表可读「相关性 + 分散效应」, 不可读「最优权重就是 x%」。")
    print("  ⚠ 单位是「当日每笔平均净收益」, 不是账户级收益率; 两腿同口径, 可横向比较。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
