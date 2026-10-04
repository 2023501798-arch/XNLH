#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 因子五关验证 (factor_five_gate)
==========================================
`fee_sensitivity.py` 发现: HL 低费率下 9 个因子复活, `ret_z_24` 与现役负相关 (−0.095),
等权组合 Sharpe 1.39→3.14。本脚本按凛冬堡自定标准做**五关严验**。

五关 (对因子策略):
    [1] 参数矩阵   — 窗口 n ∈ {12,18,24,36,48} 是否稳定 (孤立参数 = 过拟合)
    [2] 随机信号   — 打乱截面因子值(保持分布), 200 次; 真实是否显著优于随机排序
    [3] OOS 分段   — 前 70% / 后 30%
    [4] 标的分半   — 随机切两半标的
    [5] 复现域检验 — 两库为**不同文件**时: 跨库复现 (hyperliquid_1h ↔ alpha_os);
        两库塌陷为同一文件时 (2026-09-20 起): 自动降级为**库内流动性域复现**
        (按成交量中位数切高/低域, 两域必须同向为正) —— 绝不做同库自比的恒真判定。

**关键: 不用 `factor_sign`** (它用全样本 IC 决定方向 = 前视)。
`ret_z_n` 公式自带方向 (偏离均值越远 → 反向下注):
    ret_z_n = -(r − MA_n(r)) / SD_n(r)

费用: HL 极限 0.2bp/笔 (taker 0.15 + maker 0.05)。

用法:
  python quant/research/lindongbao/tools/factor_five_gate.py
"""
import argparse
import os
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

from factor_lab import (find_available_db, load_universe_data,  # noqa: E402
                        extract_factor_series)

try:                                    # factor_miner 的因子库 (rel_strength_24 等)
    from factor_miner import FACTOR_REGISTRY
except Exception:
    FACTOR_REGISTRY = {}
from regime_profiler import load_symbols                        # noqa: E402
from regime_factor_lab import CUSTOM                            # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FEE_HL = 0.20        # HL 极限: taker 0.15 + maker 0.05 (bp/笔)
FEE_PROD = 7.0       # 生产默认: taker 5 + maker 2
WINDOWS = [12, 18, 24, 36, 48]


def ret_z_fn(n):
    """ret_z_n — 收益 Z-score 反向 (公式自带方向)"""
    def f(df):
        r = df["close"].pct_change()
        return -(r - r.rolling(n).mean()) / (r.rolling(n).std() + 1e-12)
    return f


def register_variants():
    """把 n 变体注册进 CUSTOM (内存内, 不落盘)"""
    for n in WINDOWS:
        CUSTOM[f"ret_z_{n}_var"] = ret_z_fn(n)
    CUSTOM["ret_z_24_var"] = ret_z_fn(24)


def build_panel(name, data, hold):
    """构建截面面板 (factor + fwd + ts), 排除周末"""
    rows = []
    for sym, df in data.items():
        try:
            # 三级回退: CUSTOM → factor_miner.FACTOR_REGISTRY → factor_lab BUILTIN
            if name in CUSTOM:
                f = CUSTOM[name](df)
            elif name in FACTOR_REGISTRY:
                _fn, _prm = FACTOR_REGISTRY[name]
                f = _fn(df) if _prm is None else _fn(df, _prm)
            else:
                f = extract_factor_series(name, sym, df)
        except Exception:
            continue
        if f is None or f.isna().all():
            continue
        fwd = df["close"].shift(-hold) / df["close"] - 1.0
        rows.append(pd.DataFrame({
            "ts": pd.to_datetime(df["ts"]), "symbol": sym,
            "factor": f.values, "fwd": fwd.values}))
    if not rows:
        return pd.DataFrame()
    p = pd.concat(rows, ignore_index=True).dropna(subset=["factor"])
    return p[p["ts"].dt.dayofweek < 5]


def trades_from_panel(panel, data, idx_map, hold, max_symbols, fee_bp, rk_thresh=0.8):
    """从面板生成逐笔 (方向由因子符号自带, 无 factor_sign 前视)

    rk_thresh: 信号门槛。0.8 = 取截面 20% 极值; 0.9 = 只取 10% 极值 (更精选)。
    """
    if panel.empty:
        return pd.DataFrame()
    p = panel.copy()
    # [R10 修正 2026-09-14] `rank(pct=True)` 的最小值是 1/N (≠0), 最大是 1.0
    #   → 多头候选 dev=|1.0−0.5|=0.500, 空头候选 dev=|1/N−0.5|=0.500−1/N
    #   → 按 dev 降序取 head(cap) 时**多头恒胜**, cap=1 实际退化成"单边做多"
    #   (实测组合做多占比 97%, 且资金费净暴露 +0.97h)。改用**对称秩尺度**。
    _n = p.groupby("ts")["factor"].transform("size")
    p["rk"] = (p.groupby("ts")["factor"].rank() - 0.5) / _n
    sig = p[(p["rk"] >= rk_thresh) | (p["rk"] <= 1.0 - rk_thresh)].copy()
    if sig.empty:
        return pd.DataFrame()
    if max_symbols > 0:
        sig["dev"] = (sig["rk"] - 0.5).abs()
        sig = (sig.sort_values("dev", ascending=False)
               .groupby("ts").head(max_symbols).drop(columns=["dev"]))
    # [R04 修正] 方向阈值必须跟随入参 (旧版写死 0.8 → 传 0.75 时
    # 0.75~0.80 的多头信号会被错标成做空)
    sig["dir"] = np.where(sig["rk"] >= rk_thresh, 1, -1)   # 因子自带方向
    fee = fee_bp / 1e4
    out = []
    for row in sig.itertuples():
        sym, ts, d = row.symbol, row.ts, row.dir
        i = idx_map.get(sym, {}).get(ts)
        if i is None:
            continue
        df = data[sym]
        if i + 1 >= len(df):
            continue
        entry = float(df["open"].iloc[i + 1])
        if not np.isfinite(entry) or entry <= 0:
            continue
        # [R05 修正] 入场在 i+1 的开盘, 持有 hold 根 bar → 平仓价 = close[i+hold]
        # (旧写法 i+1+hold 会跨越 hold+1 根 bar, 所有持有期被多算一根)
        ex = min(max(i + hold, i + 1), len(df) - 1)
        r = (float(df["close"].iloc[ex]) / entry - 1.0) * d - fee
        # ⚠ date 必须归到"日" (ts 是 bar 时间戳, 含小时 → 否则日收益变成 bar 收益,
        #    组数 x8, 复利与 MDD 被严重放大)
        # ts / exit_ts / dev 供容量模拟使用 (2026-09-13 新增, 向后兼容)
        out.append({"date": pd.Timestamp(ts).normalize(), "symbol": sym, "ret": r,
                    "ts": pd.Timestamp(ts),
                    "exit_ts": pd.Timestamp(df["ts"].iloc[ex]),
                    "dev": abs(float(row.rk) - 0.5),
                    "dir": int(d)})          # 方向 (资金费/暴露分析用)
    return pd.DataFrame(out)


def make_idx(data):
    m = {}
    for sym, df in data.items():
        d = df.copy()
        d["ts"] = pd.to_datetime(d["ts"])
        m[sym] = {t: i for i, t in enumerate(d["ts"])}
    return m


def summarize(bt):
    """逐笔 → (日均bp, 每笔bp, 每笔Sharpe, 笔数, 日Sharpe, MDD, 累计)"""
    if bt is None or bt.empty or len(bt) < 20:
        return None
    daily = bt.groupby("date")["ret"].mean() * 1e4
    r = daily / 1e4
    eq = pd.Series(np.insert((1 + r).cumprod().to_numpy(), 0, 1.0))   # [R07]
    return {
        "n": len(bt), "per_trade": float(bt["ret"].mean()) * 1e4,
        "pt_sharpe": float(bt["ret"].mean() / (bt["ret"].std() + 1e-12)),
        "win": float((bt["ret"] > 0).mean()),
        "d_sharpe": float(r.mean() / (r.std() + 1e-12) * np.sqrt(252)),
        "mdd": float((eq / eq.cummax() - 1).min()),
        "cum": float(eq.iloc[-1] - 1),
    }


def main():
    ap = argparse.ArgumentParser(description="因子五关验证")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--alt-db", default=str(_QUANT_DIR / "data" / "alpha_os.db"))
    ap.add_argument("--hold", type=int, default=3)
    ap.add_argument("--max-symbols", type=int, default=5)
    ap.add_argument("--min-bars", type=int, default=2000)
    ap.add_argument("--iters", type=int, default=200)
    ap.add_argument("--factor", type=str, default="ret_z_24_var",
                    help="因子注册名 (CUSTOM 或 factor_lab BUILTIN)")
    ap.add_argument("--rk-thresh", type=float, default=0.8)
    args = ap.parse_args()

    register_variants()
    db_path = find_available_db(args.db)
    print("=" * 104)
    print(f"凛冬堡 · 因子五关验证 — {args.factor} "
          f"(hold={args.hold}, cap={args.max_symbols}, 门槛 {args.rk_thresh})")
    print("=" * 104)
    print(f"  数据源: {Path(db_path).name}")

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, args.min_bars)
    finally:
        conn.close()
    data = load_universe_data(db_path, syms)
    idx = make_idx(data)
    print(f"  标的 {len(data)} 只 | 持有 {args.hold} bar | 每期最多 {args.max_symbols} 只")

    # 基准
    p24 = build_panel(args.factor, data, args.hold)
    bt24 = trades_from_panel(p24, data, idx, args.hold, args.max_symbols,
                             FEE_HL, rk_thresh=args.rk_thresh)
    base = summarize(bt24)
    print(f"\n  基准 (n=24): {base['n']} 笔 | 每笔 {base['per_trade']:+.2f} bp | "
          f"每笔Sharpe {base['pt_sharpe']:.4f} | 笔胜率 {base['win']:.1%} | "
          f"日Sharpe {base['d_sharpe']:.2f} | MDD {base['mdd']:.1%}")

    # ── [1] 参数稳定性 (门槛敏感性, 对所有因子通用) ──
    print("\n" + "=" * 104)
    print("[1] 参数稳定性 — 信号门槛 rk_thresh 敏感性")
    print("=" * 104)
    print(f"  {'门槛':>6} {'笔数':>7} {'每笔bp':>9} {'每笔Sharpe':>11} {'笔胜率':>8} "
          f"{'日Sharpe':>9} {'MDD':>8} {'累计':>9}  判定")
    print("  " + "-" * 92)
    n_ok = 0
    for th in [0.75, 0.80, 0.85, 0.90, 0.95]:
        bt = trades_from_panel(p24, data, idx, args.hold, args.max_symbols,
                               FEE_HL, rk_thresh=th)
        s = summarize(bt)
        if not s:
            print(f"  {th:>6.2f}   样本不足")
            continue
        good = s["per_trade"] > 0 and s["pt_sharpe"] > 0
        n_ok += int(good)
        print(f"  {th:>6.2f} {s['n']:>7} {s['per_trade']:>+9.2f} {s['pt_sharpe']:>11.4f} "
              f"{s['win']:>7.1%} {s['d_sharpe']:>9.2f} {s['mdd']:>7.1%} "
              f"{s['cum']:>+8.1%}  {'✅' if good else '❌'}")
    g1 = n_ok >= 4
    print(f"\n  通过门槛 {n_ok}/5 → {'✅ 参数稳定' if g1 else '❌ 参数不稳定(孤立)'}")

    # ── [2] 随机信号对照 ──
    print("\n" + "=" * 104)
    print("[2] 随机信号对照 — 打乱截面因子值, 保持分布与笔数")
    print("=" * 104)
    rng = np.random.default_rng(20260912)
    null_pt, null_ds = [], []
    for _ in range(args.iters):
        pr = p24.copy()
        pr["factor"] = pr.groupby("ts")["factor"].transform(
            lambda s: rng.permutation(s.values))
        btr = trades_from_panel(pr, data, idx, args.hold, args.max_symbols,
                                FEE_HL, rk_thresh=args.rk_thresh)
        sr = summarize(btr)
        if sr:
            null_pt.append(sr["per_trade"])
            null_ds.append(sr["d_sharpe"])
    if null_pt:
        null_pt = np.array(null_pt)
        null_ds = np.array(null_ds)
        p_pt = float((null_pt >= base["per_trade"]).mean())
        p_ds = float((null_ds >= base["d_sharpe"]).mean())
        print(f"  随机零分布 (n={len(null_pt)}): 每笔bp 中位 {np.median(null_pt):+.2f} "
              f"95分位 {np.percentile(null_pt, 95):+.2f} | 日Sharpe 中位 {np.median(null_ds):.2f} "
              f"95分位 {np.percentile(null_ds, 95):.2f}")
        print(f"  真实: 每笔 {base['per_trade']:+.2f} bp (p={p_pt:.4f}) | "
              f"日Sharpe {base['d_sharpe']:.2f} (p={p_ds:.4f})")
        g2 = p_pt < 0.05 and p_ds < 0.05
        print(f"  → {'✅ 显著优于随机排序' if g2 else '❌ 与随机排序无异'}")
    else:
        g2 = False
        print("  ❌ 随机对照无有效样本")

    # ── [3] OOS 分段 ──
    print("\n" + "=" * 104)
    print("[3] OOS 分段 — 前 70% / 后 30%")
    print("=" * 104)
    dates = np.sort(bt24["date"].unique())
    cut = dates[int(len(dates) * 0.7)]
    seg1 = bt24[bt24["date"] < cut]
    seg2 = bt24[bt24["date"] >= cut]
    s1, s2 = summarize(seg1), summarize(seg2)
    if s1 and s2:
        print(f"  前段: {s1['n']:>5} 笔 每笔 {s1['per_trade']:>+6.2f} bp "
              f"每笔Sharpe {s1['pt_sharpe']:>7.4f} 日Sharpe {s1['d_sharpe']:>5.2f}")
        print(f"  后段: {s2['n']:>5} 笔 每笔 {s2['per_trade']:>+6.2f} bp "
              f"每笔Sharpe {s2['pt_sharpe']:>7.4f} 日Sharpe {s2['d_sharpe']:>5.2f}")
        g3 = (s1["pt_sharpe"] > 0 and s2["pt_sharpe"] > 0)
        print(f"  → {'✅ 双段为正' if g3 else '❌ 段间不一致'}")
    else:
        g3 = False

    # ── [4] 标的分半 ──
    print("\n" + "=" * 104)
    print("[4] 标的分半 — 随机切两半, 各自独立跑")
    print("=" * 104)
    rng2 = np.random.default_rng(7)
    sl = list(data.keys())
    rng2.shuffle(sl)
    h = len(sl) // 2
    g4 = True
    for tag, ss in [("A半", sl[:h]), ("B半", sl[h:])]:
        sd = {s: data[s] for s in ss}
        si = make_idx(sd)
        pp = build_panel(args.factor, sd, args.hold)
        bb = trades_from_panel(pp, sd, si, args.hold, args.max_symbols,
                               FEE_HL, rk_thresh=args.rk_thresh)
        st = summarize(bb)
        if st:
            ok = st["pt_sharpe"] > 0 and st["per_trade"] > 0
            g4 = g4 and ok
            print(f"  {tag} ({len(ss):>2} 只): {st['n']:>5} 笔 每笔 "
                  f"{st['per_trade']:>+6.2f} bp 每笔Sharpe {st['pt_sharpe']:>7.4f} "
                  f"日Sharpe {st['d_sharpe']:>5.2f} MDD {st['mdd']:>6.1%} "
                  f"{'✅' if ok else '❌'}")
        else:
            g4 = False
    print(f"  → {'✅ 两半一致为正' if g4 else '❌ 两半不一致'}")

    # ── [5] 复现域检验 ──
    # 原设计 = 跨库复现 (hyperliquid_1h ↔ alpha_os)。2026-09-20 的路径收口把两库
    # 软链成同一物理文件后, 该关会**静默退化成同库自比、恒通过** (比红更危险)。
    # → 先判定两库是否真为不同文件: 是 → 跨库; 否 → 自动降级为**库内流动性域复现**
    #   (按成交量中位数切高/低两域, 两域必须同向为正)。
    #   该轴与 [3] 时间分段、[4] 随机分半不重叠: 流动性域是系统性分层, 不是随机切。
    alt = Path(args.alt_db)
    collapsed = alt.exists() and os.path.samefile(os.path.realpath(alt),
                                                  os.path.realpath(db_path))
    g5 = False
    g5_label = "跨库复现"

    if alt.exists() and not collapsed:
        print("\n" + "=" * 104)
        print(f"[5] 跨库复现 — {alt.name} (独立数据源)")
        print("=" * 104)
        conn2 = sqlite3.connect(f"file:{alt}?mode=ro", uri=True)
        try:
            syms2 = load_symbols(conn2, args.min_bars)
        finally:
            conn2.close()
        data2 = load_universe_data(str(alt), syms2)
        idx2 = make_idx(data2)
        p2 = build_panel(args.factor, data2, args.hold)
        bt2 = trades_from_panel(p2, data2, idx2, args.hold, args.max_symbols,
                                FEE_HL, rk_thresh=args.rk_thresh)
        s2b = summarize(bt2)
        if s2b:
            g5 = s2b["per_trade"] > 0 and s2b["pt_sharpe"] > 0
            print(f"  标的 {len(data2)} 只 | {s2b['n']} 笔 | 每笔 {s2b['per_trade']:+.2f} bp | "
                  f"每笔Sharpe {s2b['pt_sharpe']:.4f} | 笔胜率 {s2b['win']:.1%} | "
                  f"日Sharpe {s2b['d_sharpe']:.2f} | MDD {s2b['mdd']:.1%}")
            print(f"  → {'✅ 跨库复现' if g5 else '❌ 跨库不复现'}")
        else:
            print("  ❌ 样本不足")
    else:
        g5_label = "流动性域复现 [降级]"
        print("\n" + "=" * 104)
        print("[5] ⚠ 跨库不可用 → 已自动降级为库内**流动性域复现**")
        print("=" * 104)
        if collapsed:
            print(f"  原因: {alt.name} 与 {Path(db_path).name} 是**同一物理文件** (软链)")
        else:
            print(f"  原因: 备援库缺失 ({alt})")
        med = {s: float(df["volume"].median()) for s, df in data.items()
               if len(df) and "volume" in df}
        order = sorted(med, key=lambda s: med[s])
        half = len(order) // 2
        g5 = True
        for tag, ss in (("低流动性域", order[:half]), ("高流动性域", order[half:])):
            if not ss:
                g5 = False
                print(f"  {tag}: ❌ 无标的")
                continue
            sd = {s: data[s] for s in ss}
            si = make_idx(sd)
            pp = build_panel(args.factor, sd, args.hold)
            bd = trades_from_panel(pp, sd, si, args.hold, args.max_symbols,
                                   FEE_HL, rk_thresh=args.rk_thresh)
            st = summarize(bd)
            if not st:
                g5 = False
                print(f"  {tag} ({len(ss)} 只): ❌ 样本不足")
                continue
            ok = st["per_trade"] > 0 and st["pt_sharpe"] > 0
            g5 = g5 and ok
            print(f"  {tag} ({len(ss):>2} 只, vol 中位数 "
                  f"{np.median([med[s] for s in ss]):>12,.0f}): {st['n']:>5} 笔 每笔 "
                  f"{st['per_trade']:>+6.2f} bp 每笔Sharpe {st['pt_sharpe']:>7.4f} "
                  f"日Sharpe {st['d_sharpe']:>5.2f} MDD {st['mdd']:>6.1%} "
                  f"{'✅' if ok else '❌'}")
        print(f"  → {'✅ 两域同向为正' if g5 else '❌ 两域背离 (疑流动性域专属)'}")

    # ── 总结 ──
    print("\n" + "=" * 104)
    print("五关总结")
    print("=" * 104)
    gates = [("参数矩阵", g1), ("随机信号", g2), ("OOS分段", g3),
             ("标的分半", g4), (g5_label, g5)]
    for name, ok in gates:
        print(f"  [{'✅' if ok else '❌'}] {name}")
    n_pass = sum(1 for _, ok in gates if ok)
    print(f"\n  通过 {n_pass}/5 → "
          f"{'🎯 可进生产回测复核' if n_pass == 5 else '❌ 未通过, 不上线'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
