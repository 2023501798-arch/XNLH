#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 前视代理 ER 扫描 (proxy_er_scan)
==========================================
**动机**: `standby_eval.py` 【8】置换检验发现 —— 「震荡反抽 × Gate OFF」窗口
备用因子收益 **+13.97 bp (p=0.0040, t=2.79)**, 且现役在同窗口 **−3.05 bp**。
但该窗口用**当日完整 ER** 判定 → 收盘后才知道 → **前视**, 无法交易。

**本脚本回答**: 盘中 (14:00 UTC 入场时点) 可得的代理信号, 能否识别该窗口?

真实 ER 口径 (regime_factor_lab.build_regime_frame):
    disp = (日内close − 日内open) / open
    amp  = (日内high − 日内low) / open
    er   = |disp| / amp
    震荡反抽 = 0.20 <= er < 0.45

代理候选 (只用首根 bar, 即 13:00 开盘后 1 小时):
    H1_ER   = |首小时涨跌| / 首小时振幅      ← 直接类比
    H1_DISP = 首小时涨跌方向

检验两关:
    [A] 代理 vs 真实分类的一致率 (准确率 / 召回 / 精确)
    [B] ★关键★ 用代理分组后, 备用因子收益是否仍显著? (置换检验)
        —— 只要 [B] 过关, 即使 [A] 一般也有实用价值

用法:
  python quant/research/lindongbao/proxy_er_scan.py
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
from regime_profiler import load_symbols, label_regime          # noqa: E402
from standby_eval import backup_trades                          # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ER_LO, ER_HI = 0.20, 0.45     # label_regime 的震荡反抽区间


def day_metrics(data, min_bars_day=6):
    """每标的按日聚合 → 全日指标 + 首根 bar 指标 → 市场等权"""
    frames = []
    for sym, df in data.items():
        d = df.copy()
        d["dt"] = pd.to_datetime(d["ts"])
        d = d[d["dt"].dt.dayofweek < 5].sort_values("dt")
        d["date"] = d["dt"].dt.date
        g = d.groupby("date")

        day = pd.DataFrame({
            "open": g["open"].first(), "close": g["close"].last(),
            "high": g["high"].max(), "low": g["low"].min(),
            "n": g["close"].size(),
        })
        day = day[day["n"] >= min_bars_day]
        day["disp"] = (day["close"] - day["open"]) / (day["open"] + 1e-12)
        day["amp"] = (day["high"] - day["low"]) / (day["open"] + 1e-12)
        day["er"] = day["disp"].abs() / (day["amp"] + 1e-12)

        first = g[["open", "high", "low", "close"]].first()
        first["h1_disp"] = (first["close"] - first["open"]) / (first["open"] + 1e-12)
        first["h1_amp"] = (first["high"] - first["low"]) / (first["open"] + 1e-12)
        first["h1_er"] = first["h1_disp"].abs() / (first["h1_amp"] + 1e-12)

        j = day.join(first[["h1_disp", "h1_er"]], how="inner")
        frames.append(j[["disp", "er", "h1_disp", "h1_er"]])

    allm = pd.concat(frames)
    mkt = allm.groupby(level=0).mean()
    mkt.index = pd.to_datetime(mkt.index)
    mkt["regime"] = [label_regime(r.er, r.disp) for r in mkt.itertuples()]
    return mkt


def perm_p(obs, arr, n_grp, rng, n_iter=5000):
    null = np.array([
        arr[rng.choice(len(arr), n_grp, replace=False)].mean()
        for _ in range(n_iter)])
    return float((null >= obs).mean()), null


def main():
    ap = argparse.ArgumentParser(description="前视代理 ER 扫描")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--factor", default="ema_dist_24_rev")
    ap.add_argument("--hold", type=int, default=3)
    ap.add_argument("--max-symbols", type=int, default=5)
    ap.add_argument("--min-bars", type=int, default=2000)
    args = ap.parse_args()

    db_path = find_available_db(args.db)
    print("=" * 100)
    print("凛冬堡 · 前视代理 ER 扫描 (盘中能否识别「震荡反抽」?)")
    print("=" * 100)
    print(f"  数据源: {db_path}")

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, args.min_bars)
        demo = pd.read_sql(
            "SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? "
            "ORDER BY ts DESC LIMIT 8", conn, params=[syms[0]])
    finally:
        conn.close()
    data = load_universe_data(db_path, syms)
    print(f"  标的 {len(data)} 只")

    d = demo.copy()
    d["dt"] = pd.to_datetime(d["ts"])
    print(f"\n  ── ts 语义确认 (标的 {syms[0]} 最近 8 根) ──")
    print(f"  {d[['dt', 'open', 'close']].sort_values('dt').to_string(index=False)}")
    hrs = sorted(d["dt"].dt.hour.unique())
    print(f"  覆盖小时(UTC): {hrs}")

    mkt = day_metrics(data)
    print(f"\n  市场日线序列: {len(mkt)} 天 "
          f"({mkt.index.min().date()} ~ {mkt.index.max().date()})")

    bt = backup_trades(args.factor, data, args.hold, max_symbols=args.max_symbols)
    bt["date"] = pd.to_datetime(bt["date"])
    bak = bt.groupby("date")["ret"].mean() * 1e4

    idx = mkt.index.intersection(bak.index)
    m = mkt.loc[idx]
    b = bak.loc[idx]
    print(f"  对齐样本: {len(idx)} 天 | 备用因子基准 {b.mean():+.2f} bp")

    # ── [A] 代理 vs 真实分类一致率 ──
    print("\n" + "=" * 100)
    print("[A] 代理信号 vs 真实「震荡反抽」分类 (全日口径)")
    print("=" * 100)
    truth = (m["er"] >= ER_LO) & (m["er"] < ER_HI)
    cands = {
        "H1_ER ∈ [0.20,0.45)": (m["h1_er"] >= ER_LO) & (m["h1_er"] < ER_HI),
        "H1_ER ∈ [0.15,0.55)": (m["h1_er"] >= 0.15) & (m["h1_er"] < 0.55),
        "H1_DISP ∈ [-1%,+1%]": m["h1_disp"].abs() <= 0.01,
        "H1_DISP ∈ [-2%,+2%]": m["h1_disp"].abs() <= 0.02,
    }
    print(f"  真实震荡反抽天数: {int(truth.sum())} / {len(m)} ({truth.mean():.1%})")
    print(f"\n  {'代理':<24} {'命中':>5} {'召回':>7} {'精确':>7} {'准确率':>7}")
    print("  " + "-" * 58)
    for name, pred in cands.items():
        hit = int((pred & truth).sum())
        rec = hit / max(int(truth.sum()), 1)
        pre = hit / max(int(pred.sum()), 1)
        acc = float((pred == truth).mean())
        print(f"  {name:<24} {hit:>5} {rec:>6.1%} {pre:>7.1%} {acc:>7.1%}")

    # ── [B] 关键: 用代理分组后备用因子是否仍显著 ──
    print("\n" + "=" * 100)
    print("[B] ★关键★ 用「盘中代理」分组, 备用因子收益是否仍显著?")
    print("=" * 100)
    rng = np.random.default_rng(20260912)
    arr = b.values

    def bucket_report(label, mask, note=""):
        mk = mask.reindex(b.index, fill_value=False)
        sub = b[mk]
        if len(sub) < 5:
            print(f"  {label:<34} n={len(sub):>3}  样本不足")
            return
        obs = float(sub.mean())
        p, _ = perm_p(obs, arr, len(sub), rng)
        flag = "✅" if p < 0.05 else "❌"
        print(f"  {label:<34} n={len(sub):>3} 日均 {obs:>+7.2f} bp | "
              f"胜率 {(sub > 0).mean():>5.1%} | p={p:.4f} {flag} {note}")

    print(f"  {'分组 (盘中 14:00 可得)':<34} {'天数':>4} {'日均bp':>9}  "
          f"{'胜率':>6}   置换检验")
    print("  " + "-" * 84)
    bucket_report("[对照] 真实全日 震荡反抽", truth, "← 前视基线")
    bucket_report("代理 H1_ER 同档", cands["H1_ER ∈ [0.20,0.45)"])
    bucket_report("代理 H1_ER 放宽", cands["H1_ER ∈ [0.15,0.55)"])
    bucket_report("代理 H1_ER < 0.45 (排除趋势)", m["h1_er"] < ER_HI)
    bucket_report("代理 |H1_DISP| <= 1%", cands["H1_DISP ∈ [-1%,+1%]"])
    bucket_report("代理 |H1_DISP| <= 2%", cands["H1_DISP ∈ [-2%,+2%]"])
    bucket_report("[对照] 非震荡反抽 (真实)", ~truth)

    print("\n" + "=" * 100)
    print("判读")
    print("=" * 100)
    print("  ✅ = 该组日均显著高于随机抽同样天数的均值 (置换 p < 0.05)")
    print("  [B] 组若出现显著代理 → 前视卡点被突破, p=0.004 的信号变成可交易策略")
    print("  若全部 ❌ → 盘中信息不足以识别窗口, 课题到此为止")
    return 0


if __name__ == "__main__":
    sys.exit(main())
