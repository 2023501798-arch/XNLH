#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 门槛×容量联合扫描 (thresh_scan)
==========================================
**动机**: `factor_five_gate` 显示 `ret_z_24` 在生产库上五关 4/5,
唯一缺口是随机对照的日Sharpe 显著性 (p=0.12); 障碍是**容量**
(需并发 9, 生产 `max_positions=5`)。

**本脚本找唯一不需要改架构的路径**: 提高信号门槛 (`rk_thresh`) ——
只取截面最极端的 10%/5% 标的, 减少笔数、提高每笔质量, 适配 5 仓位上限。

扫描: rk_thresh ∈ {0.80, 0.85, 0.90, 0.95} × max_symbols ∈ {1, 2, 3}

用法:
  python quant/research/lindongbao/thresh_scan.py
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
_RESEARCH = _HERE.parent
_QUANT_DIR = _RESEARCH.parent
for _p in [str(_QUANT_DIR), str(_RESEARCH), str(_HERE)]:
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

from factor_lab import find_available_db, load_universe_data   # noqa: E402
from regime_profiler import load_symbols                        # noqa: E402
from factor_five_gate import (                                  # noqa: E402
    build_panel, trades_from_panel, make_idx, summarize,
    register_variants, FEE_HL,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

THRESHES = [0.80, 0.85, 0.90, 0.95]
CAPS = [1, 2, 3]


def main():
    ap = argparse.ArgumentParser(description="门槛×容量联合扫描")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "alpha_os.db"))
    ap.add_argument("--hold", type=int, default=3)
    ap.add_argument("--min-bars", type=int, default=2000)
    args = ap.parse_args()

    register_variants()
    db_file = find_available_db(args.db)
    print("=" * 108)
    print("凛冬堡 · 门槛×容量联合扫描 — 能否在 5 仓位上限下兑现 ret_z_24?")
    print("=" * 108)
    print(f"  数据源: {Path(db_file).name} | 费用: HL 极限 {FEE_HL} bp/笔 | "
          f"持有 {args.hold} bar")

    conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, args.min_bars)
    finally:
        conn.close()
    data = load_universe_data(db_file, syms)
    idx = make_idx(data)
    print(f"  标的 {len(data)} 只\n")

    print(f"  {'门槛':>6} {'每bar':>6} {'笔数':>7} {'笔/天':>7} {'并发≈':>6} "
          f"{'每笔bp':>8} {'每笔Sharpe':>11} {'笔胜率':>7} {'日Sharpe':>9} "
          f"{'MDD':>8} {'累计':>8}")
    print("  " + "-" * 104)
    best = None
    for th in THRESHES:
        for cap in CAPS:
            p = build_panel("ret_z_24_var", data, args.hold)
            bt = trades_from_panel(p, data, idx, args.hold, cap, FEE_HL,
                                   rk_thresh=th)
            s = summarize(bt)
            if not s:
                continue
            per_day = s["n"] / 159.0
            conc = per_day * args.hold / 8.0
            # 适配 5 仓位: 并发 <= 5 且 日Sharpe 越高越好
            tag = ""
            if conc <= 5.5 and (best is None or s["d_sharpe"] > best[3]):
                best = (th, cap, conc, s["d_sharpe"], s)
                tag = "  ⭐ 5仓位内最优"
            print(f"  {th:>6.2f} {cap:>6} {s['n']:>7} {per_day:>7.1f} {conc:>6.1f} "
                  f"{s['per_trade']:>+8.2f} {s['pt_sharpe']:>11.4f} {s['win']:>6.1%} "
                  f"{s['d_sharpe']:>9.2f} {s['mdd']:>7.1%} {s['cum']:>+7.1%}{tag}")

    print("\n" + "=" * 108)
    print("判读")
    print("=" * 108)
    if best:
        th, cap, conc, ds, s = best
        print(f"  5 仓位上限内最优: 门槛 rk>={th:.2f} × 每bar {cap} 笔")
        print(f"    并发≈{conc:.1f} | 笔数 {s['n']} | 每笔 {s['per_trade']:+.2f} bp | "
              f"笔胜率 {s['win']:.1%}")
        print(f"    日Sharpe {ds:.2f} | MDD {s['mdd']:.1%} | 累计 {s['cum']:+.1%}")
        print(f"\n  参考: 现役 (HL费率) 日Sharpe 1.39 | MDD −3.6% | 累计 +6.0%")
        verdict = "✅ 优于现役, 值得走完整五关" if ds > 1.39 else "❌ 未优于现役"
        print(f"  → {verdict}")
    else:
        print("  ❌ 无配置能在 5 仓位内产生有效样本")
    return 0


if __name__ == "__main__":
    sys.exit(main())
