#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 生产池 + 因子评估 (pool_factor_eval)
==============================================
**用生产选股模块的历史决策作为标的池**, 在池内运行反转因子,
回答: "选股模块加持"后, 因子的真实效果如何?

背景: `fee_sensitivity` 已发现"生产库比 HL 库好得多"(+14.38 vs +3.27 bp/笔),
      说明**标的池质量**对因子效果影响巨大。本脚本直接复用生产的选股结果。

数据:
    quant/data/universe_rolling_v2.json   每期(周二) → Top N 标的 + 评分
    quant/data/alpha_os.db                生产库 OHLCV (标的格式一致: XXXUSDT)

对比: 池内 (选股加持) vs 全市场 (无选股)

用法:
  python quant/research/lindongbao/tools/pool_factor_eval.py
  python quant/research/lindongbao/tools/pool_factor_eval.py --hold 1 --cap 1
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
_RESEARCH = _HERE.parents[1]
_QUANT_DIR = _RESEARCH.parent
import sys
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
    register_variants, FEE_HL,
)
from thresh_scan import load_data_auto                          # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

POOLS_JSON = _QUANT_DIR / "data" / "universe_rolling_v2.json"
FACTORS = [("reversal_12h", "reversal_12h"),
           ("range_pos_24", "range_pos_24"),
           ("ret_z_24", "ret_z_24_var")]


def load_pools(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    return sorted((pd.Timestamp(k), [x["symbol"] for x in v]) for k, v in d.items())


def main():
    ap = argparse.ArgumentParser(description="生产池 + 因子评估")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "alpha_os.db"))
    ap.add_argument("--pools", default=str(POOLS_JSON))
    ap.add_argument("--hold", type=int, default=1)
    ap.add_argument("--cap", type=int, default=1)
    ap.add_argument("--rk-thresh", type=float, default=0.85)
    ap.add_argument("--min-bars", type=int, default=2000)
    args = ap.parse_args()

    register_variants()
    pools = load_pools(args.pools)
    pool_syms = set().union(*[set(s) for _, s in pools]) if pools else set()
    # alpha_os.db 符号不带 USDT 后缀 (池 json 为 XXXUSDT), 需归一化
    norm = lambda s: s.replace("USDT", "")
    pool_n = {norm(s) for s in pool_syms}

    print("=" * 106)
    print("凛冬堡 · 生产池 + 因子评估 (选股模块加持)")
    print("=" * 106)
    print(f"  池文件: {Path(args.pools).name} | 期数 {len(pools)} | "
          f"涉及标的 {len(pool_syms)} 只")
    print(f"  配置: hold={args.hold} cap={args.cap} 门槛={args.rk_thresh} | "
          f"费用 {FEE_HL} bp/笔")

    data = load_data_auto(args.db, args.min_bars)
    idx = make_idx(data)
    print(f"  数据: {Path(args.db).name} | 标的 {len(data)} 只 | "
          f"池内可得 {len(pool_n & set(data))} 只\n")

    print(f"  {'因子':<16} {'范围':<8} {'笔数':>7} {'笔/天':>7} {'并发≈':>6} "
          f"{'每笔bp':>8} {'笔胜率':>7} {'日Sharpe':>9} {'MDD':>8} {'累计':>9}")
    print("  " + "-" * 100)

    results = {}
    for label, reg in FACTORS:
        try:
            p_all = build_panel(reg, data, args.hold)
        except Exception as e:
            print(f"  {label:<16} ⚠ 因子构建失败: {e}")
            continue
        if p_all.empty:
            continue

        # ① 全市场
        bt_all = trades_from_panel(p_all, data, idx, args.hold, args.cap,
                                   FEE_HL, rk_thresh=args.rk_thresh)
        # ② 池内 (按期切片)
        parts = []
        for i, (dt, syms) in enumerate(pools):
            if len(syms) < 2:
                continue
            end = (pools[i + 1][0] if i + 1 < len(pools)
                   else dt + pd.Timedelta(days=14))
            sub = p_all[(p_all["ts"] >= dt) & (p_all["ts"] < end)
                        & (p_all["symbol"].isin([norm(s) for s in syms]))]
            if sub.empty:
                continue
            b = trades_from_panel(sub, data, idx, args.hold, args.cap,
                                  FEE_HL, rk_thresh=args.rk_thresh)
            if not b.empty:
                b["period"] = i
                parts.append(b)
        bt_pool = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()

        for tag, bt in [("池内", bt_pool), ("全市场", bt_all)]:
            s = summarize(bt)
            if not s:
                continue
            nd = max(bt["date"].nunique(), 1)
            per_day = s["n"] / nd
            conc = per_day * args.hold / 8.0
            results[(label, tag)] = (s, conc)
            print(f"  {label:<16} {tag:<8} {s['n']:>7} {per_day:>7.1f} {conc:>6.1f} "
                  f"{s['per_trade']:>+8.2f} {s['win']:>6.1%} {s['d_sharpe']:>9.2f} "
                  f"{s['mdd']:>7.1%} {s['cum']:>+8.1%}")

    # ── 结论 ──
    print("\n" + "=" * 106)
    print("结论")
    print("=" * 106)
    print("  参考 现役(hold=3, HL费率): 每笔 +5.24 bp | 日Sharpe 1.39 | "
          "MDD −3.6% | 累计 +6.0%")
    for (label, tag), (s, conc) in sorted(results.items()):
        if tag != "池内":
            continue
        allv = results.get((label, "全市场"))
        gain = ""
        if allv:
            gain = (f" | vs 全市场: 每笔 {s['per_trade'] - allv[0]['per_trade']:+.2f}bp, "
                    f"Sharpe {s['d_sharpe'] - allv[0]['d_sharpe']:+.2f}")
        verdict = "✅ 优于现役" if s["d_sharpe"] > 1.39 else "⚠ 未超现役"
        print(f"  {label:<16} 池内 日Sharpe {s['d_sharpe']:.2f} | "
              f"MDD {s['mdd']:.1%} | 累计 {s['cum']:+.1%}{gain}  {verdict}")
    print("\n  注: '池内' = 只在该期选股模块选出的标的上开仓, 已含 5 标的轮换约束。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
