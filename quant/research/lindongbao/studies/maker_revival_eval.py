#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · maker 形态复活验证 (maker_revival_eval)
==================================================
**背景**：`DECISION_BRIEF.md` §六 —— 组合被证伪，唯一还活着的形态是
「**不穿价差**」（S1: +1.68bp / Sharpe 1.54）。本脚本验证它能否变成现实。

**做法**（沿用 `hanging_garden/tools/maker_execution_sim.py` 的 bar 级成交模型）：
    1. 信号选出后，**不市价进**，而是在 close×(1∓δ) 挂限价单
    2. 之后 `max_wait` 根 bar 内，若 low ≤ 挂单价（多）/ high ≥ 挂单价（空）→ 成交
    3. 未触及 → **空仓，该信号收益记 0**（这就是"掉幅"）
    4. 成交后持有 hold 根 bar 以 close 出场
    5. 成本：进场 maker 单边 + 出场按 taker/maker 两档分别算

**判据**（DECISION_BRIEF §六）：成交率**掉幅 < 30%**（即成交率 > 70%）
且全信号净收益为正 → 可复活；否则此路关闭。

用法:
  python quant/research/lindongbao/studies/maker_revival_eval.py
  python quant/research/lindongbao/studies/maker_revival_eval.py --db quant/data/alpha_os.db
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

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

COMBO = ["reversal_12h", "range_pos_24"]
MAKER = 0.29          # bp/笔 (HIP-3 growth mode)
TAKER = 0.86


def collect_signals(data, idx, hold, cap, th):
    """选出信号 (R10 对称秩 + cap 优先级) —— 执行方式由本脚本另行建模"""
    parts = []
    for f in COMBO:
        p = build_panel(f, data, hold)
        if p.empty:
            continue
        bt = trades_from_panel(p, data, idx, hold, cap, 0.0, rk_thresh=th)
        if not bt.empty:
            parts.append(bt)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def simulate_maker(sig, data, idx, delta_bp, max_wait, hold, ex_fee_bp):
    """挂单成交模拟 → (成交笔, 未成交笔, 每股净收益 bp 序列)"""
    d = delta_bp / 1e4
    filled, unfilled = [], []
    for row in sig.itertuples():
        sym, ts, direction = row.symbol, row.ts, int(row.dir)
        i = idx.get(sym, {}).get(ts)
        if i is None:
            continue
        df = data[sym]
        c = float(df["close"].iloc[i])
        if not np.isfinite(c) or c <= 0:
            continue
        limit = c * (1 - d) if direction > 0 else c * (1 + d)
        fill_j = None
        for j in range(i + 1, min(i + 1 + max_wait, len(df))):
            lo, hi = float(df["low"].iloc[j]), float(df["high"].iloc[j])
            if (direction > 0 and lo <= limit) or (direction < 0 and hi >= limit):
                fill_j = j
                break
        if fill_j is None:
            unfilled.append(0.0)
            continue
        ex = min(fill_j + hold, len(df) - 1)
        gross = (float(df["close"].iloc[ex]) / limit - 1.0) * direction
        net = gross * 1e4 - MAKER - ex_fee_bp          # 进 maker + 出 ex_fee
        filled.append(net)
        unfilled.append(net)
    return np.array(filled), np.array(unfilled)


def summarize(vals, dates=None):
    if len(vals) == 0:
        return np.nan, np.nan
    m = float(np.mean(vals))
    if dates is None:
        return m, np.nan
    s = pd.Series(vals, index=pd.Index(dates))
    day = s.groupby(level=0).mean()
    sh = float(day.mean() / (day.std() + 1e-12) * np.sqrt(252)) if len(day) > 5 else np.nan
    return m, sh


def main():
    ap = argparse.ArgumentParser(description="maker 形态复活验证")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--hold", type=int, default=1)
    ap.add_argument("--cap", type=int, default=1)
    ap.add_argument("--rk-thresh", type=float, default=0.85)
    ap.add_argument("--min-bars", type=int, default=2000)
    ap.add_argument("--deltas", default="5,10,20,30,50", help="挂单让价 (bp), 逗号分隔")
    ap.add_argument("--max-wait", type=int, default=1, help="挂单等待根数")
    args = ap.parse_args()

    register_variants()
    data = load_data_auto(args.db, args.min_bars)
    idx = make_idx(data)
    sig = collect_signals(data, idx, args.hold, args.cap, args.rk_thresh)
    if sig.empty:
        print("无信号")
        return 1
    dates = pd.to_datetime(sig["ts"], utc=True).dt.tz_localize(None).dt.normalize().values

    print("=" * 100)
    print("凛冬堡 · maker 形态复活验证")
    print("=" * 100)
    print(f"  数据: {Path(args.db).name} ({len(data)} 标的) | 信号 {len(sig)} 笔 | "
          f"hold={args.hold} cap={args.cap} 门槛={args.rk_thresh} | "
          f"挂单等待 {args.max_wait} 根 bar")
    print(f"  费率: 进 maker {MAKER}bp; 出 taker {TAKER}bp / maker {MAKER}bp")

    print("\n【基准】taker 形态（下一根开盘市价进, 100% 成交, 双边 taker）")
    base = sig["ret"].values * 1e4 - TAKER * 2
    m0, sh0 = summarize(base, dates)
    print(f"  全信号每笔 {m0:+.2f}bp | Sharpe {sh0:.2f}   "
          f"← 被证伪的形态（S2 口径还要再扣价差 1.5bp → 归零）")

    print("\n【挂单形态】δ 扫描 (δ = 让价, 越大越容易成交但价格越差)")
    print(f"  {'δ(bp)':>6} {'成交率':>8} {'成交笔':>7} {'未成交':>7} "
          f"{'成交单每笔':>11} {'全信号每笔':>11} {'出taker Sharpe':>15} {'出maker每笔':>12}")
    print("  " + "-" * 92)
    rows = []
    for dp in [float(x) for x in args.deltas.split(",")]:
        fi_t, all_t = simulate_maker(sig, data, idx, dp, args.max_wait,
                                     args.hold, TAKER)
        fi_m, all_m = simulate_maker(sig, data, idx, dp, args.max_wait,
                                     args.hold, MAKER)
        n = len(sig)
        rate = len(fi_t) / max(n, 1)
        m_all, sh_all = summarize(all_t, dates)
        print(f"  {dp:>6.0f} {rate:>8.1%} {len(fi_t):>7} {n - len(fi_t):>7} "
              f"{np.mean(fi_t) if len(fi_t) else np.nan:>+11.2f} {m_all:>+11.2f} "
              f"{sh_all:>15.2f} {np.mean(all_m) if len(all_m) else np.nan:>+12.2f}")
        rows.append((dp, rate, m_all, sh_all, np.mean(all_m)))

    print("\n" + "=" * 100)
    print("判据核对 (DECISION_BRIEF §六: 成交率掉幅 < 30% 且全信号净收益 > 0)")
    print("=" * 100)
    ok = [r for r in rows if r[1] > 0.70 and r[2] > 0]
    if ok:
        print(f"  ✅ 有 {len(ok)} 个 δ 同时满足 → **可复活**，最优 δ={ok[0][0]:.0f}bp "
              f"(成交率 {ok[0][1]:.1%}, 全信号每笔 {ok[0][2]:+.2f}bp, Sharpe {ok[0][3]:.2f})")
    else:
        best = max(rows, key=lambda r: r[2])
        print(f"  ❌ 没有任何 δ 同时满足 → **此路关闭**")
        print(f"     最好的一档: δ={best[0]:.0f}bp → 成交率 {best[1]:.1%}, "
              f"全信号每笔 {best[2]:+.2f}bp, Sharpe {best[3]:.2f}")
    print("\n  读法: 挂单的代价有二 —— ①未成交的信号收益记 0（掉幅）")
    print("        ②逆向选择：价格回落到你挂单价才成交，成交的那批本就偏弱")
    return 0


if __name__ == "__main__":
    sys.exit(main())
