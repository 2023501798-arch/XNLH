#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 事中减损规则模拟 (fuse_sim)
======================================
**背景**: 事前减损已证伪 (`loss_guard_scan.py`: 现役无系统性亏损时段, 21 个特征层全为正)。
本脚本转向**事中减损** —— 不预测坏日子, 只用"刚刚发生了什么"决定是否减仓/停手。

**核心问题** (决定一切):

    连亏之后, 现役的次日收益是正是负?
    ├── 为负 → 熔断有效 (躲开亏损延续)
    └── 为正 → 熔断有害 (错过均值回归反弹) ★ 可能的陷阱

候选规则 (全部事中, 零预测):
    R1 连亏2天 → 停1天          R2 连亏3天 → 停1天
    R3 连亏3天 → 停3天          R4 单日大亏 → 停1天
    R5 连亏2天 → 仓位减半        R6 峰值回撤 → 停手

评价: 累计收益 / 年化 Sharpe / MDD / 触发次数
铁律: 规则只用 t 时刻及之前的信息, 无前视。

用法:
  python quant/research/lindongbao/fuse_sim.py
  python quant/research/lindongbao/fuse_sim.py --db quant/data/alpha_os.db
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent      # quant/research/lindongbao
_RESEARCH = _HERE.parent                     # quant/research
_QUANT_DIR = _RESEARCH.parent                # quant
for _p in [str(_QUANT_DIR), str(_RESEARCH), str(_HERE)]:
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

from factor_lab import find_available_db, load_universe_data   # noqa: E402
from regime_profiler import load_symbols                        # noqa: E402
from standby_eval import incumb_trades                          # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PPY = 252.0     # 交易日/年 (本序列为日频)


def consec_loss_count(ser):
    """返回每日 '之前已连续亏损天数' (不含当日, 可前视)"""
    out, c = [], 0
    for v in ser.values:
        out.append(c)
        c = c + 1 if v < 0 else 0
    return pd.Series(out, index=ser.index)


def stats(ser, label):
    """日频 bp 序列的统计 (等权复利近似)"""
    r = ser / 1e4
    eq = (1 + r).cumprod()
    if len(ser) < 3:
        return None
    m, s = float(r.mean()), float(r.std())
    dd = float((eq / eq.cummax() - 1).min())
    return {
        "label": label, "n": len(ser),
        "mean_bp": m * 1e4,
        "sharpe": m / (s + 1e-12) * np.sqrt(PPY),
        "mdd": dd,
        "cum": float(eq.iloc[-1] - 1),
        "win": float((ser > 0).mean()),
        "halt_pct": float((ser == 0).mean()),
    }


def sim_fuse(inc, n_loss, stop_days):
    """连亏 n_loss 天 → 之后 stop_days 天停手 (收益记 0)"""
    res, cl, halt, trig = [], 0, 0, 0
    for v in inc.values:
        if halt > 0:
            res.append(0.0)
            halt -= 1
            continue
        res.append(v)
        cl = cl + 1 if v < 0 else 0
        if cl >= n_loss:
            halt = stop_days
            cl = 0
            trig += 1
    return pd.Series(res, index=inc.index), trig


def sim_halve(inc, n_loss):
    """连亏 n_loss 天 → 仓位减半, 盈利后恢复"""
    res, cl, half, trig = [], 0, False, 0
    for v in inc.values:
        res.append(v * (0.5 if half else 1.0))
        if v < 0:
            cl += 1
            if cl >= n_loss and not half:
                half = True
                trig += 1
        else:
            cl = 0
            half = False
    return pd.Series(res, index=inc.index), trig


def sim_bigloss(inc, thresh_bp, stop_days):
    """单日亏损超过 thresh_bp → 之后 stop_days 天停手"""
    res, halt, trig = [], 0, 0
    for v in inc.values:
        if halt > 0:
            res.append(0.0)
            halt -= 1
            continue
        res.append(v)
        if v < -thresh_bp:
            halt = stop_days
            trig += 1
    return pd.Series(res, index=inc.index), trig


def sim_dd(inc, dd_thresh, recover_ratio=0.5):
    """峰值回撤超过 dd_thresh → 停手直到回撤修复到 recover_ratio"""
    res, eq, peak, halt, trig = [], 1.0, 1.0, False, 0
    for v in inc.values:
        if halt:
            res.append(0.0)
            if eq / peak - 1 > -dd_thresh * recover_ratio:
                halt = False
            continue
        res.append(v)
        eq *= (1 + v / 1e4)
        peak = max(peak, eq)
        if eq / peak - 1 < -dd_thresh:
            halt = True
            trig += 1
    return pd.Series(res, index=inc.index), trig


def main():
    ap = argparse.ArgumentParser(description="事中减损规则模拟")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "alpha_os.db"))
    ap.add_argument("--hold", type=int, default=3)
    ap.add_argument("--min-bars", type=int, default=2000)
    args = ap.parse_args()

    db_path = find_available_db(args.db)
    print("=" * 100)
    print("凛冬堡 · 事中减损规则模拟 (不预测, 只用'刚发生了什么')")
    print("=" * 100)
    print(f"  数据源: {db_path}")

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, args.min_bars)
    finally:
        conn.close()
    data = load_universe_data(db_path, syms)
    it = incumb_trades(data, args.hold)
    it["date"] = pd.to_datetime(it["date"])
    inc = it.groupby("date")["ret"].mean() * 1e4
    base = stats(inc, "基线 (无熔断)")
    print(f"  标的 {len(data)} 只 | 现役 {len(inc)} 天 | "
          f"日均 {base['mean_bp']:+.2f} bp | 胜率 {base['win']:.1%} | "
          f"累计 {base['cum']:+.1%}")

    # ── 【1】连亏后的次日收益 (决定熔断是否有效) ──
    print("\n" + "=" * 100)
    print("【1】条件收益: 连亏 / 大亏之后的次日收益")
    print("=" * 100)
    cl = consec_loss_count(inc)
    fwd = inc.shift(-1)          # 次日收益 (此处仅用于分析, 非策略)
    print(f"  {'条件':<26} {'样本':>5} {'次日均值':>10} {'次日胜率':>9} "
          f"{'全样本对照':>11}  判定")
    print("  " + "-" * 84)
    base_fwd = float(fwd.dropna().mean())
    for n in [1, 2, 3, 4]:
        mk = cl >= n
        sub = fwd[mk & fwd.notna()]
        if len(sub) < 5:
            continue
        diff = sub.mean() - base_fwd
        verdict = ("🔴 次日更差 → 熔断可能有效" if diff < -5
                   else "🟢 次日更好 → 熔断有害(错过反弹)" if diff > 5
                   else "➖ 与基准无异")
        print(f"  连亏 ≥{n} 天后            {len(sub):>5} {sub.mean():>+10.2f} "
              f"{(sub > 0).mean():>8.1%} {base_fwd:>+11.2f}  {verdict}")
    for th in [50, 80, 120]:
        mk = inc < -th
        sub = fwd[mk & fwd.notna()]
        if len(sub) < 3:
            continue
        diff = sub.mean() - base_fwd
        verdict = ("🔴 次日更差 → 熔断可能有效" if diff < -5
                   else "🟢 次日更好 → 熔断有害" if diff > 5
                   else "➖ 与基准无异")
        print(f"  单日亏 < -{th}bp 后         {len(sub):>5} {sub.mean():>+10.2f} "
              f"{(sub > 0).mean():>8.1%} {base_fwd:>+11.2f}  {verdict}")

    # ── 【2】规则模拟 ──
    print("\n" + "=" * 100)
    print("【2】规则模拟 (对比基线)")
    print("=" * 100)
    rules = [
        ("R1 连亏2天→停1天", *sim_fuse(inc, 2, 1)),
        ("R2 连亏3天→停1天", *sim_fuse(inc, 3, 1)),
        ("R3 连亏3天→停3天", *sim_fuse(inc, 3, 3)),
        ("R4 单日亏<-80bp→停1天", *sim_bigloss(inc, 80, 1)),
        ("R5 单日亏<-120bp→停2天", *sim_bigloss(inc, 120, 2)),
        ("R6 连亏2天→减半仓", *sim_halve(inc, 2)),
        ("R7 连亏3天→减半仓", *sim_halve(inc, 3)),
        ("R8 回撤>3%→停手", *sim_dd(inc, 0.03)),
        ("R9 回撤>5%→停手", *sim_dd(inc, 0.05)),
    ]
    print(f"  {'规则':<24} {'累计':>9} {'日均bp':>9} {'Sharpe':>8} {'MDD':>8} "
          f"{'空仓占比':>9} {'触发':>5}")
    print("  " + "-" * 80)
    print(f"  {'基线 (无熔断)':<24} {base['cum']:>+9.1%} {base['mean_bp']:>+9.2f} "
          f"{base['sharpe']:>8.2f} {base['mdd']:>7.1%} {0.0:>8.1%} {'—':>5}")
    rows = []
    for label, ser, trig in rules:
        st = stats(ser, label)
        if not st:
            continue
        rows.append((label, st, trig))
        print(f"  {label:<24} {st['cum']:>+9.1%} {st['mean_bp']:>+9.2f} "
              f"{st['sharpe']:>8.2f} {st['mdd']:>7.1%} {st['halt_pct']:>8.1%} "
              f"{trig:>5}")

    # ── 【3】结论 ──
    print("\n" + "=" * 100)
    print("【3】判读")
    print("=" * 100)
    better = [(l, r) for l, r, _ in rows
              if r["sharpe"] > base["sharpe"] and r["cum"] > base["cum"]]
    dd_better = [(l, r) for l, r, _ in rows if r["mdd"] > base["mdd"]]
    if better:
        print("  ✅ 同时优于基线的规则 (Sharpe 与累计双升):")
        for l, r in better:
            print(f"     {l:<24} Sharpe {base['sharpe']:.2f}→{r['sharpe']:.2f} | "
                  f"累计 {base['cum']:+.1%}→{r['cum']:+.1%} | "
                  f"MDD {base['mdd']:.1%}→{r['mdd']:.1%}")
    else:
        print("  ❌ 无任何规则能同时提升 Sharpe 与累计收益")
    if dd_better:
        print(f"\n  🛡 能改善 MDD 的规则 ({len(dd_better)} 条):")
        for l, r in dd_better:
            print(f"     {l:<24} MDD {base['mdd']:.1%}→{r['mdd']:.1%} | "
                  f"代价: 累计 {base['cum']:+.1%}→{r['cum']:+.1%}")
    print("\n  注: 本口径为日频'每笔平均收益'复利近似, 不含杠杆/并发约束;")
    print("      结论用于方向判断, 具体参数需在生产回测 (rolling_backtest) 复核。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
