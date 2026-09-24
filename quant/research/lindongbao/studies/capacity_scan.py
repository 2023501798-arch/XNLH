#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 容量扫描 (capacity_scan)
====================================
**回答最后一个问题**: `ret_z_24` 的 alpha 需要多少并发容量才能兑现?

背景: 五关验证显示
    每bar 5 笔 (119 笔/天)  → 五关 5/5 通过, 日Sharpe 4.86, MDD −0.7%
    每bar 1 笔 (22 笔/天)   → 五关 4/5 (随机对照 p=0.34), 日Sharpe 1.00, MDD −7.0%
    → 优势依赖**高笔数分散**, 而生产 `max_positions=5`

本脚本扫 max_symbols ∈ {1,2,3,5,8,12}, 给出"容量 vs 表现"曲线,
直接回答: 生产约束下能拿到多少? 需要放宽到多少才值得做?

用法:
  python quant/research/lindongbao/studies/capacity_scan.py
"""
import argparse
import sqlite3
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

from factor_lab import find_available_db, load_universe_data   # noqa: E402
from regime_profiler import load_symbols                        # noqa: E402
from factor_five_gate import (                                  # noqa: E402
    build_panel, trades_from_panel, make_idx, summarize,
    register_variants, FEE_HL,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CAPS = [1, 2, 3, 5, 8, 12]


def scan(data, idx, hold, cap, fee):
    p = build_panel("ret_z_24_var", data, hold)
    bt = trades_from_panel(p, data, idx, hold, cap, fee)
    s = summarize(bt)
    if not s:
        return None
    # 并发持仓估计: 笔数/天 × hold_bar / bars_per_day(8)
    per_day = s["n"] / 159.0
    s["per_day"] = per_day
    s["concurrent"] = per_day * hold / 8.0
    return s


def run_on(tag, db_file, args):
    conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, args.min_bars)
    finally:
        conn.close()
    data = load_universe_data(db_file, syms)
    idx = make_idx(data)
    print(f"\n  ── {tag}: {Path(db_file).name} ({len(data)} 只) ──")
    print(f"  {'每bar笔数':>9} {'总笔数':>7} {'笔/天':>7} {'并发≈':>6} {'每笔bp':>8} "
          f"{'每笔Sharpe':>11} {'笔胜率':>7} {'日Sharpe':>9} {'MDD':>8} {'累计':>8}")
    print("  " + "-" * 100)
    rows = []
    for cap in CAPS:
        s = scan(data, idx, args.hold, cap, FEE_HL)
        if not s:
            continue
        rows.append((cap, s))
        print(f"  {cap:>9} {s['n']:>7} {s['per_day']:>7.1f} {s['concurrent']:>6.1f} "
              f"{s['per_trade']:>+8.2f} {s['pt_sharpe']:>11.4f} {s['win']:>6.1%} "
              f"{s['d_sharpe']:>9.2f} {s['mdd']:>7.1%} {s['cum']:>+7.1%}")
    return rows


def main():
    ap = argparse.ArgumentParser(description="容量扫描")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--alt-db", default=str(_QUANT_DIR / "data" / "alpha_os.db"))
    ap.add_argument("--hold", type=int, default=3)
    ap.add_argument("--min-bars", type=int, default=2000)
    args = ap.parse_args()

    register_variants()
    print("=" * 104)
    print("凛冬堡 · 容量扫描 — ret_z_24 需要多少并发容量?")
    print("=" * 104)
    print(f"  费用: HL 极限 {FEE_HL} bp/笔 | 持有 {args.hold} bar")

    hl = run_on("HL 库", find_available_db(args.db), args)
    alt = Path(args.alt_db)
    if alt.exists():
        run_on("生产库", str(alt), args)

    print("\n" + "=" * 104)
    print("判读")
    print("=" * 104)
    if hl:
        # 找满足"每笔>0 且 日Sharpe>2"的最小容量
        good = [c for c, s in hl if s["per_trade"] > 0 and s["d_sharpe"] > 2.0]
        print(f"  HL 库: 日Sharpe > 2.0 所需最小每bar笔数 = "
              f"{min(good) if good else '无 (全部 <2.0)'}")
        mono = all(hl[i][1]["d_sharpe"] <= hl[i + 1][1]["d_sharpe"]
                   for i in range(len(hl) - 1))
        print(f"  单调性: {'✅ 随容量单调改善' if mono else '⚠ 非单调'}")
    print("\n  生产现状: max_positions=5 (并发约 5)")
    print("  结论: 若最小所需容量 > 生产上限 → 该因子在当前架构下无法兑现")
    return 0


if __name__ == "__main__":
    sys.exit(main())
