#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 急坠事件扩样本扫描 (crash_event_scan)
================================================
**动机**: 门禁填空方案的证据只有 n=2 个门禁周期(15 个交易日), 无法证明可重复。
面包度门禁历史太短(`alpha_os.db` 仅 116 天), 无法在那个口径上扩样本。

**换路子**: 用**价格层面的「急坠事件」**替代门禁 —— 不依赖面包度历史长度,
在更长历史上把样本从 2 扩到几十, 直接检验核心机制:

    「市场急坠 → 超跌反弹机会密集 → 均值回归因子吃香」

若事件日的备用因子收益**显著高于**非事件日基准, 则机制成立,
n=2 的问题被"机制性证据"替代(几十次事件)。

事件定义 (只用市场等权日收益, 零参数拟合):
  E1 单日 <= -1.5%      E2 单日 <= -2.0%      E3 单日 <= -3.0%
  E4 3日累计 <= -3.0%   E5 3日累计 <= -5.0%   E6 5日累计 <= -6.0%

两组口径:
  [A] 事件当日           — 最严格的"急坠当天"
  [B] 事件日 + 后 N 日    — 对应门禁"触发后持续停手"的真实形态

用法:
  python quant/research/lindongbao/crash_event_scan.py
  python quant/research/lindongbao/crash_event_scan.py --factor ema_dist_24_rev --fwd 5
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
from standby_eval import backup_trades                          # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def market_daily(data):
    """市场等权日收益: 每标的按 UTC 日取末根 close → pct_change → 截面中位数

    用中位数而非均值: 少数标的的极端跳价不会污染"市场急坠"的定义。
    """
    cols = {}
    for sym, df in data.items():
        d = df[["ts", "close"]].copy()
        d["ts"] = pd.to_datetime(d["ts"])
        s = d.groupby(d["ts"].dt.date)["close"].last()
        cols[sym] = s.pct_change()
    panel = pd.DataFrame(cols)
    mkt = panel.median(axis=1, skipna=True).dropna()
    mkt.index = pd.to_datetime(mkt.index)
    return mkt


def welch_t(a, b):
    """Welch t 统计量 (不假设等方差)"""
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return float("nan")
    se = np.sqrt(a.var(ddof=1) / na + b.var(ddof=1) / nb)
    return float((a.mean() - b.mean()) / (se + 1e-12))


def expand_forward(mask, fwd):
    """事件日 + 之后 fwd 日 全部标记 (对应门禁"触发后持续停手"的形态)"""
    out = mask.copy()
    for i in range(1, fwd + 1):
        out = out | mask.shift(i, fill_value=False)
    return out


def main():
    ap = argparse.ArgumentParser(description="急坠事件扩样本扫描")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--factor", default="ema_dist_24_rev")
    ap.add_argument("--hold", type=int, default=3)
    ap.add_argument("--max-symbols", type=int, default=5)
    ap.add_argument("--min-bars", type=int, default=2000)
    ap.add_argument("--fwd", type=int, default=3, help="事件后延续天数 (默认 3)")
    args = ap.parse_args()

    db_path = find_available_db(args.db)
    print("=" * 100)
    print("凛冬堡 · 急坠事件扩样本扫描")
    print("=" * 100)
    print(f"  数据源: {db_path}")
    print(f"  候选因子: {args.factor} | 持有 {args.hold} bar | 每期最多 {args.max_symbols} 标的")

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, args.min_bars)
    finally:
        conn.close()
    data = load_universe_data(db_path, syms)
    mkt = market_daily(data)
    print(f"  标的 {len(data)} 只 | 市场日收益序列 {len(mkt)} 天 "
          f"({mkt.index.min().date()} ~ {mkt.index.max().date()})")

    bt = backup_trades(args.factor, data, args.hold, max_symbols=args.max_symbols)
    if bt.empty:
        print("  ❌ 备用因子无成交, 退出")
        return 1
    bt["date"] = pd.to_datetime(bt["date"])
    bak = bt.groupby("date")["ret"].mean() * 1e4     # bp
    print(f"  备用因子日收益序列 {len(bak)} 天")

    idx = mkt.index.intersection(bak.index)
    m, b = mkt.loc[idx], bak.loc[idx]
    print(f"  对齐后共同样本: {len(idx)} 天")
    print(f"\n  全样本基准: 日均 {b.mean():>+7.2f} bp | 波动 {b.std():>6.1f} bp | "
          f"胜率 {(b > 0).mean():>5.1%}")

    rules = [
        ("E1 单日 ≤ -1.5%", m <= -0.015),
        ("E2 单日 ≤ -2.0%", m <= -0.020),
        ("E3 单日 ≤ -3.0%", m <= -0.030),
        ("E4 3日累计 ≤ -3.0%", m.rolling(3).sum() <= -0.030),
        ("E5 3日累计 ≤ -5.0%", m.rolling(3).sum() <= -0.050),
        ("E6 5日累计 ≤ -6.0%", m.rolling(5).sum() <= -0.060),
    ]

    for tag, fwd in [("[A] 事件当日", 0), (f"[B] 事件日+后{args.fwd}日", args.fwd)]:
        print("\n" + "=" * 100)
        print(f"{tag} — 备用因子表现 (单位 bp)")
        print("=" * 100)
        print(f"  {'事件定义':<22} {'事件天数':>8} {'事件日均':>10} {'基准日均':>10} "
              f"{'差值':>9} {'t值':>7} {'事件胜率':>9} {'基准胜率':>9}")
        print("  " + "-" * 94)
        for name, mask in rules:
            mask = mask.fillna(False)
            if fwd:
                mask = expand_forward(mask, fwd)
            ev = b[mask.reindex(b.index, fill_value=False)]
            ot = b[~mask.reindex(b.index, fill_value=False)]
            if len(ev) < 3:
                print(f"  {name:<22} {len(ev):>8}   样本不足")
                continue
            t = welch_t(ev.values, ot.values)
            flag = " ✅" if (t > 2.0 and ev.mean() > ot.mean()) else ""
            print(f"  {name:<22} {len(ev):>8} {ev.mean():>+10.2f} {ot.mean():>+10.2f} "
                  f"{ev.mean() - ot.mean():>+9.2f} {t:>7.2f} "
                  f"{(ev > 0).mean():>8.1%} {(ot > 0).mean():>8.1%}{flag}")

    # ── 门禁周期置换检验: n=2 的 +17.10bp 是机制还是噪声? ──
    print("\n" + "=" * 100)
    print("【门禁周期 vs 随机抽样】置换检验")
    print("=" * 100)
    try:
        from regime_profiler import load_breadth_state
        from regime_factor_lab import build_regime_frame
        breadth_db = str(_QUANT_DIR / "data" / "alpha_os.db")
        regime_df = build_regime_frame(db_path, args.min_bars)
        gate_df, _ = load_breadth_state(breadth_db, list(regime_df.index))
        gm = dict(zip(pd.to_datetime(gate_df["date"]).dt.normalize(),
                      gate_df["gate"]))
        on_idx = [d for d in b.index
                  if gm.get(pd.Timestamp(d).normalize()) == "ON"]
        if len(on_idx) < 3:
            print(f"  门禁 ON 天在样本内只有 {len(on_idx)} 天, 无法检验")
        else:
            arr = b.values
            n_on = len(on_idx)
            obs = float(b.loc[on_idx].mean())
            rng = np.random.default_rng(20260912)
            null = np.array([
                arr[rng.choice(len(arr), n_on, replace=False)].mean()
                for _ in range(5000)])
            pval = float((null >= obs).mean())
            print(f"  门禁 ON 在样本内 {n_on} 天 | 观测日均 {obs:>+.2f} bp")
            print(f"  随机抽 {n_on} 天的零分布: 中位 {np.median(null):>+.2f} | "
                  f"90分位 {np.percentile(null, 90):>+.2f} | "
                  f"95分位 {np.percentile(null, 95):>+.2f} | "
                  f"最大 {null.max():>+.2f}")
            print(f"  → 置换检验 p = {pval:.4f}  "
                  f"{'✅ 显著, 非随机' if pval < 0.05 else '❌ 不显著, 与随机抽天数无异(噪声)'}")

        # 门禁 ON 日是否落入价格急坠事件?
        m2 = m.reindex(b.index)
        for name, mask in [("E2 单日≤-2.0%", m2 <= -0.020),
                           ("E3 单日≤-3.0%", m2 <= -0.030)]:
            mk = mask.fillna(False)
            hit = sum(1 for d in on_idx
                      if mk.reindex(b.index).loc[d])
            print(f"  门禁 {n_on} 天中落入「{name}」: {hit} 天 "
                  f"({hit / max(n_on, 1):.0%})")
    except Exception as e:
        print(f"  置换检验跳过: {type(e).__name__}: {e}")

    print("\n" + "=" * 100)
    print("判读")
    print("=" * 100)
    print("  ✅ 标记 = 事件日均值 > 基准 且 t > 2.0 (95% 显著)")
    print("  若 [B] 组普遍显著为正 → 「急坠期均值回归吃香」的机制在几十次事件上成立,")
    print("     则 n=2 的门禁周期不再是唯一证据, 可从'巧合'升级为'规律'。")
    print("  若只有极少数规则显著 → 机制不成立或极弱, 应重新审视填空方案。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
