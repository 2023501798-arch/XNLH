#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 候选因子 × 5仓位约束 联合扫描 (candidate_scan)
==========================================================
**动机**: `fee_sensitivity` 发现 9 个因子在 HL 低费率下复活, 但只深挖了 `ret_z_24`。
本脚本对**全部方向明确的反转类因子**, 在**生产 5 仓位约束**下寻找各自最优配置。

只测**反转类** (因子公式自带方向, 无需 factor_sign 前视):
    ret_z_n / ema_dist_24_rev / range_pos_24 / vol_weighted_rev_12 / reversal_12h

约束: 并发 ≈ (笔/天 × hold / 8) ≤ 5   [生产 max_positions=5]

扫描: 因子 × hold{1,2,3} × cap{1,2,3} × 门槛{0.85,0.90,0.95}

用法:
  python quant/research/lindongbao/tools/candidate_scan.py
  python quant/research/lindongbao/tools/candidate_scan.py --db quant/data/stock_perp.db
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
    register_variants, FEE_HL,
)
from thresh_scan import load_data_auto                          # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 反转类 (公式自带方向: 因子值高 = 超跌 = 做多)
REV_FACTORS = ["ret_z_n", "ema_dist_24_rev", "range_pos_24",
               "vol_weighted_rev_12", "reversal_12h"]
HOLDS = [1, 2, 3]
CAPS = [1, 2, 3]
THRESHES = [0.85, 0.90, 0.95]
MAX_CONC = 5.0


def main():
    ap = argparse.ArgumentParser(description="候选因子×5仓位约束扫描")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "alpha_os.db"))
    ap.add_argument("--min-bars", type=int, default=2000)
    args = ap.parse_args()

    register_variants()
    # ret_z_n 在 CUSTOM 里的注册名是 ret_z_24_var
    name_map = {"ret_z_n": "ret_z_24_var"}

    print("=" * 110)
    print("凛冬堡 · 候选因子 × 5仓位约束 联合扫描")
    print("=" * 110)
    data = load_data_auto(args.db, args.min_bars)
    idx = make_idx(data)
    print(f"  数据源: {Path(args.db).name} | 标的 {len(data)} 只 | "
          f"费用 {FEE_HL} bp/笔 | 约束: 并发 ≤ {MAX_CONC:.0f}\n")

    results = []
    for fac in REV_FACTORS:
        reg_name = name_map.get(fac, fac)
        for hold in HOLDS:
            try:
                p = build_panel(reg_name, data, hold)
            except Exception:
                continue
            if p.empty:
                continue
            for cap in CAPS:
                for th in THRESHES:
                    bt = trades_from_panel(p, data, idx, hold, cap, FEE_HL,
                                           rk_thresh=th)
                    s = summarize(bt)
                    if not s:
                        continue
                    nd = max(bt["date"].nunique(), 1)
                    conc = (s["n"] / nd) * hold / 8.0
                    if conc > MAX_CONC:
                        continue
                    results.append({
                        "factor": fac, "hold": hold, "cap": cap, "th": th,
                        "conc": conc, **{k: s[k] for k in
                                         ("n", "per_trade", "pt_sharpe",
                                          "win", "d_sharpe", "mdd", "cum")}})

    if not results:
        print("  ❌ 无组合满足约束")
        return 1

    df = pd.DataFrame(results)
    # 每个因子取 Sharpe 最优
    print("=" * 110)
    print("各因子在 5 仓位约束内的最优配置 (按日Sharpe 排序)")
    print("=" * 110)
    print(f"  {'因子':<22} {'配置':<22} {'并发':>5} {'笔数':>6} {'每笔bp':>8} "
          f"{'笔胜率':>7} {'日Sharpe':>9} {'MDD':>8} {'累计':>8}")
    print("  " + "-" * 106)
    bests = []
    for fac, g in df.groupby("factor"):
        r = g.loc[g["d_sharpe"].idxmax()]
        bests.append((fac, r))
        cfg = f"hold={int(r.hold)} cap={int(r.cap)} 门槛{r.th:.2f}"
        print(f"  {fac:<22} {cfg:<22} {r.conc:>5.1f} {int(r.n):>6} "
              f"{r.per_trade:>+8.2f} {r.win:>6.1%} {r.d_sharpe:>9.2f} "
              f"{r.mdd:>7.1%} {r.cum:>+7.1%}")
    print(f"\n  参考 现役(HL费率): 每笔 +5.24 bp | 日Sharpe 1.39 | MDD −3.6% | "
          f"累计 +6.0%")

    # 全局最优
    print("\n" + "=" * 110)
    print("全局最优 (5 仓位内)")
    print("=" * 110)
    top = sorted(bests, key=lambda x: -x[1].d_sharpe)[:3]
    for i, (fac, r) in enumerate(top, 1):
        cfg = f"hold={int(r.hold)} cap={int(r.cap)} 门槛{r.th:.2f}"
        print(f"  {i}. {fac:<22} {cfg:<22} 并发 {r.conc:.1f} | "
              f"每笔 {r.per_trade:+.2f} bp | 日Sharpe {r.d_sharpe:.2f} | "
              f"MDD {r.mdd:.1%} | 累计 {r.cum:+.1%}")

    print("\n  注: 全部配置均**未做五关**; 上表仅用于筛选'值得走五关'的候选。")

    # ── 与现役的相关性 + 等权组合 (Gate 3) ──
    print("\n" + "=" * 110)
    print("与现役的相关性 + 等权组合 (hold=1 同口径)")
    print("=" * 110)
    from standby_eval import incumb_trades
    it = incumb_trades(data, 1)
    it["date"] = pd.to_datetime(it["date"]).dt.normalize()
    inc = it.groupby("date")["ret"].mean() * 1e4
    r_inc = inc / 1e4
    eq_inc = pd.Series(np.insert((1 + r_inc).cumprod().to_numpy(), 0, 1.0))  # [R07]
    sh_inc = float(r_inc.mean() / (r_inc.std() + 1e-12) * np.sqrt(252))
    mdd_inc = float((eq_inc / eq_inc.cummax() - 1).min())
    print(f"  现役 (hold=1): {len(inc)} 天 | 每笔 {inc.mean():+.2f} bp | "
          f"日Sharpe {sh_inc:.2f} | MDD {mdd_inc:.1%} | 累计 {eq_inc.iloc[-1]-1:+.1%}")

    print(f"\n  {'候选因子':<22} {'相关r':>8} {'组合Sharpe':>11} {'组合MDD':>9} "
          f"{'组合累计':>10}  判定")
    print("  " + "-" * 76)
    for fac, r in top:
        reg = name_map.get(fac, fac)
        p = build_panel(reg, data, int(r.hold))
        bt = trades_from_panel(p, data, idx, int(r.hold), int(r.cap),
                               FEE_HL, rk_thresh=r.th)
        fd = bt.groupby("date")["ret"].mean() * 1e4
        common = inc.index.intersection(fd.index)
        if len(common) < 30:
            continue
        a, b_ = inc[common] / 1e4, fd[common] / 1e4
        corr = float(np.corrcoef(a.values, b_.values)[0, 1])
        comb = (a + b_) / 2.0
        eqc = pd.Series(np.insert((1 + comb).cumprod().to_numpy(), 0, 1.0))  # [R07]
        shc = float(comb.mean() / (comb.std() + 1e-12) * np.sqrt(252))
        mddc = float((eqc / eqc.cummax() - 1).min())
        ok = "✅ 可叠加" if corr < 0.30 else "⚠ 相关高"
        print(f"  {fac:<22} {corr:>+8.3f} {shc:>11.2f} {mddc:>8.1%} "
              f"{eqc.iloc[-1]-1:>+9.1%}  {ok}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
