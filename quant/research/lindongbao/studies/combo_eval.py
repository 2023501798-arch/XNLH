#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 多因子组合评估 (combo_eval)
======================================
**背景**: 全量扫描出 7 个"五关候选", 走完五关只剩 `reversal_12h`（5/5）+
        `range_pos_24`（早前亦 5/5）。本脚本回答三件事:

  1. 两者**彼此**的相关性（能否组合）
  2. 等权组合 vs 单因子
  3. 组合 vs 现役

配置: hold=1 / cap=1 / 门槛 0.85（生产 5 仓位内）
费用: HL 极限 0.2 bp/笔

用法:
  python quant/research/lindongbao/studies/combo_eval.py
  python quant/research/lindongbao/studies/combo_eval.py --db quant/data/alpha_os.db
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

FACTORS = ["reversal_12h", "range_pos_24"]


def daily(name, data, idx, hold, cap, th, fee):
    p = build_panel(name, data, hold)
    if p.empty:
        return pd.Series(dtype=float)
    bt = trades_from_panel(p, data, idx, hold, cap, fee, rk_thresh=th)
    if bt.empty:
        return pd.Series(dtype=float)
    return bt.groupby("date")["ret"].mean() * 1e4


def stats(ser, label):
    if len(ser) < 5:
        return None
    r = ser / 1e4
    eq = pd.Series(np.insert((1 + r).cumprod().to_numpy(), 0, 1.0))   # [R07]
    return {
        "label": label, "n": len(ser),
        "mean_bp": float(ser.mean()),
        "sharpe": float(r.mean() / (r.std() + 1e-12) * np.sqrt(252)),
        "mdd": float((eq / eq.cummax() - 1).min()),
        "cum": float(eq.iloc[-1] - 1),
        "win": float((ser > 0).mean()),
    }


def main():
    ap = argparse.ArgumentParser(description="多因子组合评估")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--hold", type=int, default=1)
    ap.add_argument("--cap", type=int, default=1)
    ap.add_argument("--rk-thresh", type=float, default=0.85)
    ap.add_argument("--min-bars", type=int, default=2000)
    args = ap.parse_args()

    register_variants()
    print("=" * 104)
    print("凛冬堡 · 多因子组合评估（hold=1 / cap=1 / 门槛 0.85）")
    print("=" * 104)

    data = load_data_auto(args.db, args.min_bars)
    idx = make_idx(data)
    print(f"  数据源: {Path(args.db).name} | 标的 {len(data)} 只\n")

    series = {}
    for f in FACTORS:
        s = daily(f, data, idx, args.hold, args.cap, args.rk_thresh, FEE_HL)
        if not s.empty:
            series[f] = s

    # 现役对照（hold=1 同口径）
    it = incumb_trades(data, args.hold)
    if not it.empty:
        it["date"] = pd.to_datetime(it["date"]).dt.normalize()
        series["现役(hold=1)"] = it.groupby("date")["ret"].mean() * 1e4

    if len(series) < 2:
        print("  ❌ 有效序列不足")
        return 1

    names = [f for f in FACTORS if f in series]
    common = series[names[0]].index
    for f in names[1:]:
        common = common.intersection(series[f].index)
    for k in series:
        common = common.intersection(series[k].index)
    print(f"  对齐样本: {len(common)} 天\n")

    # ── 【1】相关性矩阵 ──
    print("=" * 104)
    print("【1】相关性矩阵（日收益，hold=1 同口径）")
    print("=" * 104)
    keys = list(series.keys())
    print("  " + " " * 16 + "".join(f"{k[:12]:>14}" for k in keys))
    for a in keys:
        line = f"  {a[:14]:<16}"
        for b in keys:
            x, y = series[a][common] / 1e4, series[b][common] / 1e4
            r = float(np.corrcoef(x.values, y.values)[0, 1])
            line += f"{r:>+14.3f}"
        print(line)

    # ── 【2】单因子 vs 组合 ──
    print("\n" + "=" * 104)
    print("【2】单因子 vs 等权组合")
    print("=" * 104)
    print(f"  {'方案':<28} {'天数':>5} {'日均bp':>9} {'日Sharpe':>9} {'MDD':>8} "
          f"{'胜率':>7} {'累计':>9}")
    print("  " + "-" * 84)
    rows = {}
    for k in keys:
        st = stats(series[k][common], k)
        if st:
            rows[k] = st
            print(f"  {k:<28} {st['n']:>5} {st['mean_bp']:>+9.2f} {st['sharpe']:>9.2f} "
                  f"{st['mdd']:>7.1%} {st['win']:>6.1%} {st['cum']:>+8.1%}")
    if len(names) >= 2:
        comb = sum(series[f][common] for f in names) / len(names)
        st = stats(comb, "组合")
        if st:
            rows["组合(等权)"] = st
            tag = " ← 组合"
            print(f"  {'组合(等权)':<28} {st['n']:>5} {st['mean_bp']:>+9.2f} "
                  f"{st['sharpe']:>9.2f} {st['mdd']:>7.1%} {st['win']:>6.1%} "
                  f"{st['cum']:>+8.1%}{tag}")
        # 与现役再组合
        if "现役(hold=1)" in series:
            c2 = (comb + series["现役(hold=1)"][common]) / 2.0
            st2 = stats(c2, "组合+现役")
            if st2:
                print(f"  {'组合 + 现役(等权)':<28} {st2['n']:>5} {st2['mean_bp']:>+9.2f} "
                      f"{st2['sharpe']:>9.2f} {st2['mdd']:>7.1%} {st2['win']:>6.1%} "
                      f"{st2['cum']:>+8.1%}")

    # ── 【3】判读 ──
    print("\n" + "=" * 104)
    print("【3】判读")
    print("=" * 104)
    if len(names) >= 2:
        r = float(np.corrcoef((series[names[0]][common] / 1e4).values,
                              (series[names[1]][common] / 1e4).values)[0, 1])
        print(f"  两因子相关性 r = {r:+.3f} → "
              f"{'✅ 低相关, 组合有效' if abs(r) < 0.7 else '⚠ 高相关, 组合增益有限'}")
    best = max(rows.items(), key=lambda x: x[1]["sharpe"]) if rows else None
    if best:
        print(f"  最高 Sharpe: {best[0]} ({best[1]['sharpe']:.2f})")
    print(f"\n  参考 现役(hold=3, HL费率): 每笔 +5.24 bp | 日Sharpe 1.39 | MDD −3.6%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
