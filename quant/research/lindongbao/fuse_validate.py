#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 熔断规则验证 (fuse_validate)
======================================
`fuse_sim.py` 报出 R3 (连亏3天→停3天) 三项全面改善:
    Sharpe 3.18→3.58 | 累计 +23.9%→+26.5% | MDD −4.2%→−3.4%

但**参数非单调**是危险信号 (R1 连亏2天反而更差)。上线前必须过三关:

    [1] 参数矩阵   —— 是否只有一个孤立格子在发光? (孤立 = 过拟合)
    [2] 随机触发对照 —— 同样"停手次数×天数"但随机选日子, 能否复制该收益?
                       (能复制 = 停手本身无价值, 只是"少交易")
    [3] OOS 分段   —— 前 70% / 后 30% 是否同向

全过才可谈实盘; 任一不过则视为噪声。

用法:
  python quant/research/lindongbao/fuse_validate.py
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
from standby_eval import incumb_trades                          # noqa: E402
from fuse_sim import sim_fuse, sim_halve, stats                 # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def random_halt(arr, n_trig, stop_days, rng):
    """随机选 n_trig 个起点, 各停 stop_days 天 (保持'停手预算'不变)"""
    n = len(arr)
    mask = np.zeros(n, dtype=bool)
    starts = rng.choice(n, n_trig, replace=False)
    for s in starts:
        mask[s:min(s + stop_days, n)] = True
    return np.where(mask, 0.0, arr)


def main():
    ap = argparse.ArgumentParser(description="熔断规则验证")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "alpha_os.db"))
    ap.add_argument("--hold", type=int, default=3)
    ap.add_argument("--min-bars", type=int, default=2000)
    ap.add_argument("--iters", type=int, default=500)
    ap.add_argument("--losses", type=str, default="1,2,3,4,5")
    ap.add_argument("--stops", type=str, default="1,2,3,5")
    args = ap.parse_args()

    db_path = find_available_db(args.db)
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, args.min_bars)
    finally:
        conn.close()
    data = load_universe_data(db_path, syms)
    it = incumb_trades(data, args.hold)
    it["date"] = pd.to_datetime(it["date"])
    inc = it.groupby("date")["ret"].mean() * 1e4
    base = stats(inc, "base")

    print("=" * 100)
    print("凛冬堡 · 熔断规则验证 (参数矩阵 + 随机触发对照 + OOS)")
    print("=" * 100)
    print(f"  数据: {db_path.name} | 现役 {len(inc)} 天 | "
          f"基线 Sharpe {base['sharpe']:.2f} | 累计 {base['cum']:+.1%} | "
          f"MDD {base['mdd']:.1%}")

    losses = [int(x) for x in args.losses.split(",") if x.strip()]
    stops = [int(x) for x in args.stops.split(",") if x.strip()]

    # ── [1] 参数矩阵 ──
    print("\n" + "=" * 100)
    print("[1] 参数矩阵 — 累计收益 (行=连亏N天触发, 列=停手M天)")
    print("=" * 100)
    print(f"  {'N\\M':<6}" + "".join(f"{m:>12}" for m in stops) + f"{'触发次数':>12}")
    print("  " + "-" * (6 + 12 * len(stops) + 12))
    grid_cum, grid_sh = {}, {}
    for n_loss in losses:
        cells, trigs = [], []
        for m in stops:
            ser, trig = sim_fuse(inc, n_loss, m)
            st = stats(ser, f"N{n_loss}M{m}")
            grid_cum[(n_loss, m)] = st["cum"]
            grid_sh[(n_loss, m)] = st["sharpe"]
            trigs.append(trig)
            mark = "*" if st["cum"] > base["cum"] else " "
            cells.append(f"{st['cum']:>+10.1%}{mark}")
        print(f"  {n_loss:<6}" + "".join(f"{c:>12}" for c in cells)
              + f"{trigs[0]:>12}")
    print(f"\n  * = 优于基线 ({base['cum']:+.1%})")
    print(f"\n  同表 Sharpe:")
    print(f"  {'N\\M':<6}" + "".join(f"{m:>12}" for m in stops))
    print("  " + "-" * (6 + 12 * len(stops)))
    for n_loss in losses:
        cells = []
        for m in stops:
            mark = "*" if grid_sh[(n_loss, m)] > base["sharpe"] else " "
            cells.append(f"{grid_sh[(n_loss, m)]:>11.2f}{mark}")
        print(f"  {n_loss:<6}" + "".join(f"{c:>12}" for c in cells))

    n_ok = sum(1 for v in grid_cum.values() if v > base["cum"])
    n_all = len(grid_cum)
    print(f"\n  优于基线的格子: {n_ok}/{n_all} "
          f"({'✅ 大面积改善, 非孤立' if n_ok > n_all * 0.6 else '⚠ 改善零散, 有过拟合嫌疑'})")

    # ── [2] 随机触发对照 ──
    print("\n" + "=" * 100)
    print("[2] 随机触发对照 — 同样停手预算, 随机选日子能否复制?")
    print("=" * 100)
    print(f"  (每个规则重复 {args.iters} 次随机对照)")
    print(f"\n  {'规则':<16} {'真实累计':>10} {'随机中位':>10} {'随机95分位':>11} "
          f"{'p值':>8}  判定")
    print("  " + "-" * 76)
    rng = np.random.default_rng(20260912)
    key_rules = []
    for n_loss in losses:
        for m in stops:
            ser, trig = sim_fuse(inc, n_loss, m)
            st = stats(ser, f"N{n_loss}M{m}")
            if st["cum"] <= base["cum"] or trig < 3:
                continue
            key_rules.append((n_loss, m, st, trig))

    for n_loss, m, st, trig in sorted(key_rules, key=lambda x: -x[2]["cum"])[:8]:
        arr = inc.values
        null = np.array([
            (1 + random_halt(arr, trig, m, rng) / 1e4).prod() - 1
            for _ in range(args.iters)])
        p = float((null >= st["cum"]).mean())
        verdict = "✅ 显著优于随机" if p < 0.05 else "❌ 与随机停手无异"
        print(f"  连亏{n_loss}天→停{m}天    {st['cum']:>+9.1%} "
              f"{np.median(null):>+9.1%} {np.percentile(null, 95):>+10.1%} "
              f"{p:>8.3f}  {verdict}")

    # ── [3] OOS 分段 ──
    print("\n" + "=" * 100)
    print("[3] OOS 分段 — 前 70% / 后 30%")
    print("=" * 100)
    cut = int(len(inc) * 0.7)
    seg1, seg2 = inc.iloc[:cut], inc.iloc[cut:]
    b1, b2 = stats(seg1, "b1"), stats(seg2, "b2")
    print(f"  基线: 前段 Sharpe {b1['sharpe']:.2f} 累计 {b1['cum']:+.1%} | "
          f"后段 Sharpe {b2['sharpe']:.2f} 累计 {b2['cum']:+.1%}")
    print(f"\n  {'规则':<16} {'前段Sharpe':>12} {'后段Sharpe':>12} "
          f"{'前段累计':>10} {'后段累计':>10}  判定")
    print("  " + "-" * 80)
    for n_loss, m, st, trig in sorted(key_rules, key=lambda x: -x[2]["sharpe"])[:6]:
        s1, _ = sim_fuse(seg1, n_loss, m)
        s2, _ = sim_fuse(seg2, n_loss, m)
        t1, t2 = stats(s1, "s1"), stats(s2, "s2")
        both = t1["sharpe"] > b1["sharpe"] and t2["sharpe"] > b2["sharpe"]
        verdict = "✅ 双段改善" if both else "⚠ 仅单段改善"
        print(f"  连亏{n_loss}天→停{m}天    {t1['sharpe']:>12.2f} "
              f"{t2['sharpe']:>12.2f} {t1['cum']:>+9.1%} {t2['cum']:>+9.1%}  {verdict}")

    # ── [4] 标的分半稳健性 ──
    print("\n" + "=" * 100)
    print("[4] 标的分半稳健性 — 随机切两半, 规则在各自子集上是否一致?")
    print("=" * 100)
    rng2 = np.random.default_rng(7)
    sym_list = list(data.keys())
    rng2.shuffle(sym_list)
    half = len(sym_list) // 2
    probe_rules = [(2, 2), (3, 2), (3, 3), (4, 2)]
    for tag, sub_syms in [("A半", sym_list[:half]), ("B半", sym_list[half:])]:
        sub_data = {s: data[s] for s in sub_syms}
        it_sub = incumb_trades(sub_data, args.hold)
        it_sub["date"] = pd.to_datetime(it_sub["date"])
        inc_sub = it_sub.groupby("date")["ret"].mean() * 1e4
        b_sub = stats(inc_sub, "b")
        print(f"\n  {tag} ({len(sub_syms)} 只): 基线 Sharpe {b_sub['sharpe']:.2f} | "
              f"累计 {b_sub['cum']:+.1%} | MDD {b_sub['mdd']:.1%}")
        for n_loss, m in probe_rules:
            ser, trig = sim_fuse(inc_sub, n_loss, m)
            st = stats(ser, "x")
            ok = ("✅" if st["sharpe"] > b_sub["sharpe"]
                  and st["cum"] > b_sub["cum"] else "❌")
            print(f"    连亏{n_loss}→停{m}: Sharpe {st['sharpe']:>5.2f} "
                  f"({st['sharpe'] - b_sub['sharpe']:>+5.2f}) | "
                  f"累计 {st['cum']:>+6.1%} ({st['cum'] - b_sub['cum']:>+6.1%}) {ok}")

    print("\n" + "=" * 100)
    print("判读")
    print("=" * 100)
    print("  四关: [1]矩阵大面积改善 [2]显著优于随机 [3]OOS双段 [4]标的分半一致")
    print("  全过 → 可进生产回测复核; 任一不过 → 视为噪声/数据特定, 不上线")
    return 0


if __name__ == "__main__":
    sys.exit(main())
