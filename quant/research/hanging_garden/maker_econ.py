#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
做市经济性实测 —— 用 trades 的主动方 + L2 盘口, 直接测「挂单被吃后的持仓值多少」
=====================================================================
为什么这个现在能做
------------------
上一轮 (hft_l2) 的结论是「maker 不可测」: 只有 l2Book 快照时,
**「被主动成交」与「价格穿透」在 5s 采样下长得一模一样**。
trades 流补上了 `side` (主动方) —— 于是:

    side == "A"  (主动卖) → 挂买单被吃 → **做市方 = 买方 = users[0]**
    side == "B"  (主动买) → 挂卖单被吃 → **做市方 = 卖方 = users[1]**

做市方身份**可直接推导**, 不再依赖「盘口下移」这种有偏判定。

核心指标
--------
每笔成交给做市方带来的**持仓市值** (mark-to-market vs 成交价):

    edge_bp(k) = s × (mid(t+k) − P) / P × 1e4
      s = +1 若 side=="A" (做市方买入, 价格涨则赚)
      s = −1 若 side=="B" (做市方卖出, 价格跌则赚)

  · k=0 时 edge ≈ 半个价差 —— 这是「白拿」的部分
  · k>0 之后的衰减/放大 = **逆向选择**
  · 与 maker 单边费 0.29bp 比 —— 拿到的持仓值不值得这个费

口径
----
- L2 与 trades 用 `merge_asof` 按 ts 最近邻对齐 (direction=backward), 带陈旧上限
- 持有期取 L2 采样节拍的整数倍 (5/15/30/60s) —— 更短的测不了 (中位间隔 5.05s)
- 成本: HL maker 0.29bp/边 (HIP-3 growth mode 口径), 双边 0.58bp
- 样本窗口: 两份数据重叠段 09-16 13:00 → 09-18 06:00

用法
----
python3 quant/research/hanging_garden/maker_econ.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import gzip
import json
import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
PARQUET = (_HERE / "data" / "l2_clean" / "**" / "*.parquet").as_posix()
TRADES = _HERE / "data" / "trades"

HORIZONS_S = (5, 15, 30, 60)
STALE_MS = 30_000          # 对齐允许的最大陈旧 (30s)
MAKER_FEE_BP = 0.29        # 单边
MIN_TRADES = 300           # 地址排名的最小样本


def load_l2() -> pd.DataFrame:
    con = duckdb.connect()
    lv = ", ".join([f"bid{i}_px" for i in range(1, 6)]
                   + [f"ask{i}_px" for i in range(1, 6)])
    df = con.execute(f"""
        SELECT sym, ts, mid, sp_bps, {lv}
        FROM read_parquet('{PARQUET}')
        WHERE mid IS NOT NULL AND mid > 0
    """).fetchdf()
    con.close()
    # merge_asof 要求两侧都按 on-key **全局**有序 (按 sym,ts 排会报 "right keys must be sorted")
    return (df.drop_duplicates(["sym", "ts"], keep="last")
              .sort_values("ts")
              .reset_index(drop=True))


def load_trades() -> pd.DataFrame:
    rows = []
    for sym_dir in sorted(p for p in TRADES.iterdir() if p.is_dir()):
        for f in sorted(sym_dir.glob("*.jsonl.gz")):
            try:
                with gzip.open(f, "rt", encoding="utf-8") as fh:
                    for line in fh:
                        if not line.strip():
                            continue
                        try:
                            r = json.loads(line)
                        except ValueError:
                            continue
                        if r.get("data_kind") != "trade":
                            continue
                        ts, px, side = r.get("ts"), r.get("px"), r.get("side")
                        us = r.get("users") or []
                        if not isinstance(ts, int) or not px or side not in ("A", "B"):
                            continue
                        if len(us) != 2:
                            continue
                        # side=="A": 主动卖 → 做市方=买方=users[0]
                        # side=="B": 主动买 → 做市方=卖方=users[1]
                        maker = us[0] if side == "A" else us[1]
                        taker = us[1] if side == "A" else us[0]
                        rows.append((sym_dir.name, ts, float(px),
                                     float(r.get("sz") or 0.0),
                                     float(r.get("notional") or 0.0), side,
                                     maker, taker, bool(r.get("in_sess"))))
            except OSError:
                continue
    df = pd.DataFrame(rows, columns=["sym", "ts", "px", "sz", "ntl", "side",
                                     "maker", "taker", "in_sess"])
    return df.sort_values("ts").reset_index(drop=True)


def attach_mid(tr: pd.DataFrame, l2: pd.DataFrame, offset_ms: int,
               suffix: str, cols: tuple = ("mid",)) -> pd.DataFrame:
    left = tr.copy()
    left["_key"] = left["ts"] + offset_ms
    left = left.sort_values("_key")
    use = (l2[["sym", "ts", *cols]]
           .rename(columns={"ts": "_l2ts",
                            **{c: f"{c}{suffix}" for c in cols}}))
    out = pd.merge_asof(left, use, left_on="_key", right_on="_l2ts",
                        by="sym", direction="backward", tolerance=STALE_MS)
    out[f"lag{suffix}"] = out["_key"] - out["_l2ts"]
    return out.drop(columns=["_key", "_l2ts"])


def main() -> int:
    print("=" * 112)
    print("  做市经济性实测 —— 主动方 + 盘口对齐")
    print("=" * 112)

    l2 = load_l2()
    print(f"  L2 快照 {len(l2):,} 条 | 标的 {l2['sym'].nunique()} 只")
    tr = load_trades()
    print(f"  成交 {len(tr):,} 笔 | 标的 {tr['sym'].nunique()} 只")
    if tr.empty:
        print("  ❌ 无成交数据")
        return 1

    # ---- 对齐 ----
    df = attach_mid(tr, l2, 0, "0",
                    cols=("mid", "bid1_px", "ask1_px", "sp_bps"))
    for k in HORIZONS_S:
        df = attach_mid(df, l2, k * 1000, str(k))

    ok = df["mid0"].notna()
    print(f"\n  对齐成功 {ok.sum():,} / {len(df):,} 笔 ({ok.mean() * 100:.2f}%)")
    for c in ["lag0"] + [f"lag{k}" for k in HORIZONS_S]:
        v = df[c].dropna()
        if len(v):
            print(f"    {c:<8} 陈旧 中位 {np.median(v):>7,.0f}ms  "
                  f"P90 {np.percentile(v, 90):>8,.0f}ms")

    d = df[ok].copy()
    # 做市方持仓的符号: 买入(A)=+1, 卖出(B)=-1
    d["s"] = np.where(d["side"] == "A", 1.0, -1.0)
    for k in [0] + list(HORIZONS_S):
        d[f"edge{k}"] = d["s"] * (d[f"mid{k}"] - d["px"]) / d["px"] * 1e4

    # ---------------- 总体 ----------------
    print("\n" + "-" * 112)
    print("  做市方持仓 edge (bp) —— 全体成交")
    print("-" * 112)
    print(f"  {'持有期':<10}{'样本':>10}{'均值':>10}{'中位':>10}{'P25':>10}"
          f"{'P75':>10}{'胜率%':>9}{'−费后':>10}")
    for k in [0] + list(HORIZONS_S):
        v = d[f"edge{k}"].dropna()
        if not len(v):
            continue
        lbl = "瞬时(k=0)" if k == 0 else f"{k}s"
        print(f"  {lbl:<10}{len(v):>10,}{v.mean():>+10.3f}{v.median():>+10.3f}"
              f"{np.percentile(v, 25):>+10.3f}{np.percentile(v, 75):>+10.3f}"
              f"{(v > 0).mean() * 100:>9.1f}{v.mean() - MAKER_FEE_BP:>+10.3f}")
    print(f"\n  maker 单边费 {MAKER_FEE_BP}bp (HIP-3 growth mode); 双边 {MAKER_FEE_BP * 2:.2f}bp")
    print("  k=0 的均值 ≈ 半价差 (白拿部分); 之后的变化 = 逆向选择")

    # ---------------- 诊断: k=0 的 edge 是否真的等于半价差 ----------------
    print("\n" + "-" * 112)
    print("  ★ 诊断: k=0 的 edge 该不该等于实际半价差?")
    print("-" * 112)
    hs = np.where(d["side"] == "A",
                  (d["mid0"] - d["bid1_px0"]) / d["mid0"] * 1e4,
                  (d["ask1_px0"] - d["mid0"]) / d["mid0"] * 1e4)
    d["half_spread_bp"] = hs
    print(f"  实际半价差 均值 {np.nanmean(hs):>+8.3f}bp | 中位 {np.nanmedian(hs):>+8.3f}bp")
    print(f"  k=0 edge   均值 {d['edge0'].mean():>+8.3f}bp | 中位 {d['edge0'].median():>+8.3f}bp")
    print(f"  L2 记录 sp_bps 均值 {d['sp_bps0'].mean():>+8.3f}bp")
    print(f"  → 差值 {d['edge0'].mean() - np.nanmean(hs):>+8.3f}bp")
    print()
    print(f"  {'标的':<7}{'sp_bps':>9}{'实际半价差':>12}{'k=0 edge':>11}"
          f"{'偏差':>10}{'陈旧中位ms':>12}")
    for sym, g in d.groupby("sym"):
        if len(g) < 50:
            continue
        a = np.nanmean(g["half_spread_bp"])
        b = g["edge0"].mean()
        print(f"  {sym:<7}{g['sp_bps0'].mean():>9.3f}{a:>+12.3f}{b:>+11.3f}"
              f"{b - a:>+10.3f}{np.median(g['lag0']):>12,.0f}")
    print("\n  偏差若远大于 0 → k=0 的 edge 被**陈旧 mid** 污染 (中位陈旧 ~2.7s),")
    print("  它反映的是「成交前 2.7 秒的价格变化」, 不是白拿的半价差。此时应只看 Δ 趋势。")

    # ---------------- 修正后的读法 ----------------
    print("\n" + "-" * 112)
    print("  ★ 修正后的读法: 以**实际半价差**为起点, 只看之后的变化")
    print("-" * 112)
    gross = float(np.nanmean(hs))
    print(f"  {'时点':<14}{'edge(bp)':>10}{'相对白拿的Δ':>13}{'−maker费0.29':>14}   判")
    print(f"  {'白拿(半价差)':<14}{gross:>+10.3f}{0.0:>+13.3f}"
          f"{gross - MAKER_FEE_BP:>+14.3f}   {'正' if gross > MAKER_FEE_BP else '负'}")
    for k in HORIZONS_S:
        v = d[f"edge{k}"].dropna().mean()
        print(f"  {str(k) + 's 后':<14}{v:>+10.3f}{v - gross:>+13.3f}"
              f"{v - MAKER_FEE_BP:>+14.3f}   {'正' if v > MAKER_FEE_BP else '负'}")
    print()
    print(f"  → 白拿 {gross:+.3f}bp, 扣 maker 费后 {gross - MAKER_FEE_BP:+.3f}bp")
    print(f"  → 5 秒的逆向选择 {d['edge5'].mean() - gross:+.3f}bp —— "
          f"{'吃光' if abs(d['edge5'].mean() - gross) > gross - MAKER_FEE_BP else '未吃光'}全部毛利")
    print("  → 半衰期 ≈ 5 秒: 挂单成交后必须在数秒内平掉库存, 否则毛利归零")

    # ---------------- 分标的 ----------------
    print("\n" + "-" * 112)
    print("  分标的 (k=0 与 k=15s)")
    print("-" * 112)
    print(f"  {'标的':<7}{'笔数':>9}{'k=0 均值':>11}{'k=15s 均值':>12}"
          f"{'衰减bp':>10}{'k=0中位':>10}{'胜率%':>8}")
    for sym, g in d.groupby("sym"):
        e0, e15 = g["edge0"].dropna(), g["edge15"].dropna()
        if len(e0) < 50:
            continue
        print(f"  {sym:<7}{len(g):>9,}{e0.mean():>+11.3f}{e15.mean():>+12.3f}"
              f"{e15.mean() - e0.mean():>+10.3f}{e0.median():>+10.3f}"
              f"{(e0 > 0).mean() * 100:>8.1f}")

    # ---------------- 角色识别 ----------------
    print("\n" + "-" * 112)
    print("  地址角色 (做市方 vs 主动方)")
    print("-" * 112)
    mk = d.groupby("maker").size().rename("n_maker")
    tk = d.groupby("taker").size().rename("n_taker")
    role = pd.concat([mk, tk], axis=1).fillna(0)
    role["n"] = role["n_maker"] + role["n_taker"]
    role["maker_pct"] = role["n_maker"] / role["n"] * 100
    print(f"  出现在成交里的地址 {len(role):,} 个")
    print(f"  {'地址':<46}{'总笔数':>10}{'做市占比%':>11}   类型")
    top = role.sort_values("n", ascending=False).head(15)
    for addr, r in top.iterrows():
        kind = ("纯做市" if r["maker_pct"] > 80 else
                "纯主动" if r["maker_pct"] < 20 else "混合")
        print(f"  {addr:<46}{int(r['n']):>10,}{r['maker_pct']:>11.1f}   {kind}")

    # ---------------- 做市商之间的对比 ----------------
    print("\n" + "-" * 112)
    print("  按做市方地址: 谁拿到的 edge 最好? (k=15s, 样本 >= %d)" % MIN_TRADES)
    print("-" * 112)
    big = role[role["n_maker"] >= MIN_TRADES].index
    print(f"  {'做市方地址':<46}{'做市笔数':>10}{'k=0':>9}{'k=15s':>9}{'k=60s':>9}")
    rows = []
    for addr in big:
        g = d[d["maker"] == addr]
        rows.append((addr, len(g), g["edge0"].mean(),
                     g["edge15"].mean(), g["edge60"].mean()))
    for addr, n, a, b, c in sorted(rows, key=lambda x: -(x[3] if x[3] == x[3] else -9e9))[:15]:
        print(f"  {addr:<46}{n:>10,}{a:>+9.3f}{b:>+9.3f}{c:>+9.3f}")

    # ---------------- 毒性主动方 ----------------
    print("\n" + "-" * 112)
    print("  按主动方地址: 谁最「毒」? (对做市方造成的 k=15s edge 越低越毒)")
    print("-" * 112)
    print(f"  {'主动方地址':<46}{'主动笔数':>10}{'做市方k=0':>11}{'做市方k=15s':>13}")
    rows = []
    for addr in role[role["n_taker"] >= MIN_TRADES].index:
        g = d[d["taker"] == addr]
        rows.append((addr, len(g), g["edge0"].mean(), g["edge15"].mean()))
    for addr, n, a, b in sorted(rows, key=lambda x: (x[3] if x[3] == x[3] else 9e9))[:12]:
        print(f"  {addr:<46}{n:>10,}{a:>+11.3f}{b:>+13.3f}")

    print("\n" + "=" * 112)
    print("  提醒")
    print("=" * 112)
    print("  · 本表测的是**单边持仓**的市值, 不是完整往返 —— 往返还要能挂出去成交")
    print("  · L2 是变化触发 (中位 5.05s), 故 5s 以下的持有期测不了")
    print("  · 样本仅 41 小时 / 2 个交易日, 显著性弱")
    print("=" * 112)
    return 0


if __name__ == "__main__":
    sys.exit(main())
