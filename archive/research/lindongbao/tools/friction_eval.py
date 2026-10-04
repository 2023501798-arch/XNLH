#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 执行摩擦账 (friction_eval)
======================================
**问题**: 把"真实费率 + 价差 + 资金费"逐层加上去, 两腿还剩多少? 在哪一层死掉?

原理 (**线性可加, 无需重跑回测**):
    毛收益(gross) 与费率无关 → 用 `fee_bp=0` 算一次, 之后按成本假设直接扣减:
        净 = 毛 − 费率(往返) − 价差(往返) − 资金费(方向暴露 × 时长 × 费率)

成本口径 (2026-09-14 核对):
    费率  现行 `hl/broker.py:95-96`: taker 0.86bp / maker 0.29bp (HIP-3 growth mode)
          → 双边 taker 1.72 / taker进+maker出 1.15 / 双边 maker 0.58
    价差  实测 (audit_hl_liquidity): NVDA 0.92bp / SAMSUNG 1.56bp / ARM 1.88bp (全价差)
          → 市价进出 = 吃两次半价差 ≈ 1.0~1.9 bp 往返
    资金费 HL 永续**按小时结算**; 本地库无该数据 → 用参数化敏感度 (净方向暴露 × 费率)

用法:
  python quant/research/lindongbao/tools/friction_eval.py
  python quant/research/lindongbao/tools/friction_eval.py --db quant/data/alpha_os.db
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
    build_panel, trades_from_panel, make_idx, register_variants,
)
from thresh_scan import load_data_auto                          # noqa: E402
from standby_eval import incumb_trades                          # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

COMBO = ["reversal_12h", "range_pos_24"]

# 场景: (标签, 费率往返bp, 价差往返bp, 资金费 bp/小时)
SCENARIOS = [
    ("S0 现假设 (HL 极限费率)",        0.20, 0.0, 0.0),
    ("S1 真实费率 (taker进+maker出)",  1.15, 0.0, 0.0),
    ("S2 + 市价价差",                  1.15, 1.5, 0.0),
    ("S3 + 资金费 1.0bp/h",            1.15, 1.5, 1.0),
    ("S4 全 taker + 宽价差 + 2bp/h",   1.72, 3.0, 2.0),
]


def build_legs(db, args):
    """两腿**毛收益**逐笔 (不含任何费用), 带 dir / 时长"""
    data = load_data_auto(db, args.min_bars)
    idx = make_idx(data)
    out = {}

    it = incumb_trades(data, args.hold_inc)
    if not it.empty:
        it["ts"] = pd.to_datetime(it["ts"], utc=True).dt.tz_localize(None)
        it["exit_ts"] = pd.to_datetime(it["exit_ts"], utc=True).dt.tz_localize(None)
        it["gross"] = it["ret"]                       # incumb_trades 本就无费率
        out["现役"] = it

    parts = []
    for f in COMBO:
        p = build_panel(f, data, args.hold_fac)
        if p.empty:
            continue
        bt = trades_from_panel(p, data, idx, args.hold_fac, args.cap,
                               0.0, rk_thresh=args.rk_thresh)   # fee=0 → 毛
        if not bt.empty:
            parts.append(bt)
    if parts:
        com = pd.concat(parts, ignore_index=True)
        com["ts"] = pd.to_datetime(com["ts"], utc=True).dt.tz_localize(None)
        com["exit_ts"] = pd.to_datetime(com["exit_ts"], utc=True).dt.tz_localize(None)
        com["gross"] = com["ret"]
        out["组合"] = com
    return out, data


def stats(net_bp, dates):
    """日级序列 → (日均bp, Sharpe, 累计, 天数)"""
    s = pd.Series(np.asarray(net_bp, dtype=float),
                  index=pd.Index(np.asarray(dates), name="date"))
    day = s.groupby(level=0).mean()
    m, sd = float(day.mean()), float(day.std())
    eq = np.insert((1 + day.values / 1e4).cumprod(), 0, 1.0)
    return m, (m / (sd + 1e-12) * np.sqrt(252)), float(eq[-1] - 1.0), len(day)


def main():
    ap = argparse.ArgumentParser(description="执行摩擦账")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--hold-inc", type=int, default=3)
    ap.add_argument("--hold-fac", type=int, default=1)
    ap.add_argument("--cap", type=int, default=1)
    ap.add_argument("--rk-thresh", type=float, default=0.85)
    ap.add_argument("--min-bars", type=int, default=2000)
    args = ap.parse_args()

    register_variants()
    legs, data = build_legs(args.db, args)
    if not legs:
        print("无成交")
        return 1

    print("=" * 104)
    print("凛冬堡 · 执行摩擦账 —— 逐层加成本, 看在哪一层死掉")
    print("=" * 104)
    print(f"  数据: {Path(args.db).name} ({len(data)} 标的) | "
          f"现役 hold={args.hold_inc} | 组合 hold={args.hold_fac} cap={args.cap} "
          f"门槛={args.rk_thresh}")

    print("\n" + "=" * 104)
    print("【1】毛画像 (零成本) + 资金费暴露")
    print("=" * 104)
    print(f"  {'腿':<6} {'笔数':>7} {'毛每笔bp':>10} {'毛日均bp':>10} {'做多占比':>9} "
          f"{'持时(h)':>8} {'净暴露':>8} {'绝对暴露':>9}")
    print("  " + "-" * 82)
    for name, t in legs.items():
        hrs = (t["exit_ts"] - t["ts"]).dt.total_seconds() / 3600.0
        t["hours"] = hrs
        t["expo"] = t["dir"] * hrs
        gm, gs, gc, nd = stats(t["gross"] * 1e4, t["date"])
        print(f"  {name:<6} {len(t):>7} {t['gross'].mean() * 1e4:>+10.2f} {gm:>+10.2f} "
              f"{(t['dir'] > 0).mean():>8.1%} "
              f"{hrs.mean():>8.2f} {t['expo'].mean():>+8.3f} "
              f"{t['expo'].abs().mean():>9.3f}")
    print("\n  净暴露 = 方向×持时 的均值 (>0 偏多); 绝对暴露 = 均值上界, 资金费最坏情形")

    print("\n" + "=" * 104)
    print("【2】成本阶梯 (净每笔bp / 年化Sharpe / 累计)")
    print("=" * 104)
    print(f"  {'场景':<30} " + " ".join(f"{n:>22}" for n in legs))
    print("  " + "-" * 100)
    for label, fee, spread, fund in SCENARIOS:
        cells = []
        for _name, t in legs.items():
            # 资金费只按**净方向暴露**收: 多头付、空头收 (方向中性时自动抵消)
            cost = fee + spread + fund * t["expo"]
            net = (t["gross"] * 1e4 - cost).values
            _m, sh, cum, _nd = stats(net, t["date"])
            cells.append(f"{t['gross'].mean() * 1e4 - cost.mean():>+8.2f}bp "
                         f"{sh:>6.2f} {cum:>+6.1%}")
        print(f"  {label:<30} " + " ".join(f"{c:>22}" for c in cells))

    print("\n" + "=" * 104)
    print("【3】盈亏平衡: 每腿能承受多少「总成本」(bp/笔)")
    print("=" * 104)
    for name, t in legs.items():
        breakeven = t["gross"].mean() * 1e4
        print(f"  {name:<6} 毛每笔 {breakeven:>+7.2f} bp → **总成本超过此值即亏损**")
        for label, fee, spread, fund in SCENARIOS[1:]:
            tot = fee + spread + fund * float(t["expo"].mean())
            left = breakeven - tot
            flag = "✅ 存活" if left > 0 else "❌ 死亡"
            print(f"           · {label:<30} 成本 {tot:>5.2f} bp → 剩余 {left:>+6.2f} bp  {flag}")
        # 资金费单变量敏感度
        print(f"           · 资金费敏感度 (净暴露 {t['expo'].mean():+.3f} h): "
              f"费率 1bp/h → 每笔 {t['expo'].mean() * 1.0:+.3f} bp;"
              f" 2bp/h → {t['expo'].mean() * 2.0:+.3f} bp")

    print("\n" + "=" * 104)
    print("判读")
    print("=" * 104)
    print("  · 费率 1.15bp = taker 进 + maker 出 (HIP-3 现行); 全 taker 为 1.72bp")
    print("  · 价差 1.5~3.0bp = 市价进出吃两次半价差 (实测全价差 0.9~1.9bp)")
    print("  · 资金费按小时结算, 与净方向暴露挂钩; 方向中性时相互抵消")
    return 0


if __name__ == "__main__":
    sys.exit(main())
