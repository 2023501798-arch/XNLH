#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 全量因子扫描 (factor_sweep)
======================================
**背景**: `fee_sensitivity` 只测了 12 个因子（BUILTIN + CUSTOM），
但 `factor_miner.FACTOR_REGISTRY` 有近百个 —— **从未在 HL 低费率下系统性筛过**。

**问题**: 那 9 个"复活"因子，是不是全部？还有没有更强的？

**做法**: 全量扫描 × HL 极限费率 × 容量友好配置（hold=1 / cap=1 / 门槛 0.85）
→ 按 HL 净收益排序 → 挑出值得走五关的候选。

**筛选门槛**（进五关候选）:
    每笔净 > +5 bp  且  日Sharpe > 1.39（现役水平）

用法:
  python quant/research/lindongbao/tools/factor_sweep.py
  python quant/research/lindongbao/tools/factor_sweep.py --db quant/data/alpha_os.db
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
    build_panel, trades_from_panel, make_idx, summarize,
    register_variants, FEE_HL, FACTOR_REGISTRY,
)
from thresh_scan import load_data_auto                          # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 五关候选门槛
MIN_PER_TRADE = 5.0
MIN_SHARPE = 1.39          # 现役水平


def main():
    ap = argparse.ArgumentParser(description="全量因子扫描 (HL 低费率)")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--hold", type=int, default=1)
    ap.add_argument("--cap", type=int, default=1)
    ap.add_argument("--rk-thresh", type=float, default=0.85)
    ap.add_argument("--min-bars", type=int, default=2000)
    ap.add_argument("--top", type=int, default=30)
    args = ap.parse_args()

    register_variants()
    print("=" * 116)
    print("凛冬堡 · 全量因子扫描（HL 极限费率 0.2bp/笔，容量友好配置）")
    print("=" * 116)

    data = load_data_auto(args.db, args.min_bars)
    idx = make_idx(data)
    print(f"  数据源: {Path(args.db).name} | 标的 {len(data)} 只")
    print(f"  配置: hold={args.hold} cap={args.cap} 门槛={args.rk_thresh}")
    print(f"  注册表因子数: {len(FACTOR_REGISTRY)}（+ CUSTOM/BUILTIN 若干）\n")

    # 候选因子名集合: FACTOR_REGISTRY + CUSTOM + 内置
    names = []
    try:
        from regime_factor_lab import CUSTOM, BUILTIN
        names += [n for n in CUSTOM if not n.endswith("_var")]
        names += list(BUILTIN)
    except Exception:
        pass
    names += list(FACTOR_REGISTRY.keys())
    names = sorted(set(names))

    rows, failed = [], []
    print(f"  开始扫描 {len(names)} 个因子 ...")
    for i, name in enumerate(names, 1):
        try:
            p = build_panel(name, data, args.hold)
        except Exception as e:
            failed.append((name, f"{type(e).__name__}"))
            continue
        if p.empty:
            failed.append((name, "空面板"))
            continue
        try:
            bt = trades_from_panel(p, data, idx, args.hold, args.cap,
                                   FEE_HL, rk_thresh=args.rk_thresh)
        except Exception as e:
            failed.append((name, f"{type(e).__name__}"))
            continue
        s = summarize(bt)
        if not s:
            failed.append((name, "样本不足"))
            continue
        nd = max(bt["date"].nunique(), 1)
        conc = (s["n"] / nd) * args.hold / 8.0
        rows.append({"factor": name, "conc": conc, **s})
        if i % 20 == 0:
            print(f"    ... {i}/{len(names)}")

    if not rows:
        print("  ❌ 无有效结果")
        return 1

    df = pd.DataFrame(rows).sort_values("per_trade", ascending=False)
    print(f"\n  有效 {len(df)} 个 | 失败 {len(failed)} 个"
          + (f"（{', '.join(f'{n}:{r}' for n, r in failed[:6])}...）"
             if failed else ""))

    print("\n" + "=" * 116)
    print(f"【1】按每笔净收益排序 Top {args.top}")
    print("=" * 116)
    print(f"  {'因子':<22} {'每笔bp':>8} {'笔数':>7} {'并发≈':>6} {'每笔Sharpe':>11} "
          f"{'笔胜率':>7} {'日Sharpe':>9} {'MDD':>8} {'累计':>9}  标记")
    print("  " + "-" * 110)
    for r in df.head(args.top).itertuples():
        mark = ""
        if r.per_trade >= MIN_PER_TRADE and r.d_sharpe >= MIN_SHARPE:
            mark = "⭐ 五关候选"
        print(f"  {r.factor:<22} {r.per_trade:>+8.2f} {r.n:>7} {r.conc:>6.1f} "
              f"{r.pt_sharpe:>11.4f} {r.win:>6.1%} {r.d_sharpe:>9.2f} "
              f"{r.mdd:>7.1%} {r.cum:>+8.1%}  {mark}")

    print("\n" + "=" * 116)
    print("【2】五关候选（每笔 ≥ +5bp 且 日Sharpe ≥ 1.39）")
    print("=" * 116)
    cand = df[(df["per_trade"] >= MIN_PER_TRADE) & (df["d_sharpe"] >= MIN_SHARPE)]
    if cand.empty:
        print("  ❌ 无候选达标")
    else:
        print(f"  {'因子':<22} {'每笔bp':>8} {'日Sharpe':>9} {'MDD':>8} {'并发≈':>6}  复现命令")
        print("  " + "-" * 104)
        for r in cand.itertuples():
            print(f"  {r.factor:<22} {r.per_trade:>+8.2f} {r.d_sharpe:>9.2f} "
                  f"{r.mdd:>7.1%} {r.conc:>6.1f}  "
                  f"factor_five_gate.py --factor {r.factor} --hold {args.hold} "
                  f"--max-symbols {args.cap} --rk-thresh {args.rk_thresh}")
        print(f"\n  ⇒ 共 {len(cand)} 个候选，逐个走五关（`factor_five_gate.py`）")
    print("\n  参考 现役(hold=3, HL费率): 每笔 +5.24 bp | 日Sharpe 1.39 | MDD −3.6%")
    print(f"  参考 已确认候选: reversal_12h(+10.65/1.49) | range_pos_24(+3.83/1.43)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
