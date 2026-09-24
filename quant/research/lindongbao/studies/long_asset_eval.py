#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 长期资产 sleeve 可行性体检 (long_asset_eval)
======================================================
**动机**：现役之外的"第二笔钱"，可以不追求 alpha，而追求**极低换手** ——
换手趋近于零，摩擦就趋近于零（这正是本轮 1H 高换手组合失败的反面）。

**本脚本回答三个问题**：
  1. 长期持有（月度再平衡）在 4.8 年样本上是什么水平？（年化 / 波动 / Sharpe / MDD）
  2. **趋势过滤**（月线在 10 月均线之上才持有）能否显著改善 MDD？
  3. 池子的**离散度**有多大 —— 即"选错标的"的代价（也是存活偏差的量级）

⭐ **口径 = 现货（Spot），不是永续**（2026-09-14 修正）：
  - 数据源 `ohlcv_us_1d` 本身就是**现货价序列**
  - **长期资产走现货 → 没有资金费、没有滚动成本、没有强平**
  - 成本只在**换仓时**发生（一次性买卖），按换手计：
    年换手 3.26 × 2.65bp ≈ **0.086%/年**，持有期越长越趋近 0
  - ⚠️ 曾一度把"永续资金费"当作决断项 —— **那是误设**：
    只有走永续才付资金费；走现货这笔成本**不存在**。

⚠️ **存活偏差声明**：本池 93 只是"2026 年还活着的 AI/半导体股"，
2021-11 → 2026-08 的**绝对收益必然被高估**。
故本脚本的正确读法是**看"变体之间的相对差异"**（有过滤 vs 无过滤），
而**不是**看绝对年化。

数据：`alpha_os.db.ohlcv_us_1d`（93 标的 × 1200 日，2021-11 → 2026-08）

用法:
  python quant/research/lindongbao/studies/long_asset_eval.py
  python quant/research/lindongbao/studies/long_asset_eval.py --sma 6 --min-bars 1000
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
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
_QUANT = _HERE.parents[2]
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def load_daily(db, table, min_bars):
    p = _QUANT / "data" / db
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    df = pd.read_sql(f"SELECT symbol, ts, close FROM {table}", con)
    con.close()
    df["ts"] = pd.to_datetime(df["ts"])
    wide = df.pivot_table(index="ts", columns="symbol", values="close").sort_index()
    return wide.dropna(axis=1, thresh=min_bars), len(wide)


def perf(mret, label):
    mret = mret.dropna()
    if len(mret) < 12:
        return None
    nav = pd.Series(np.insert((1 + mret).cumprod().values, 0, 1.0))
    yrs = len(mret) / 12.0
    cagr = float(nav.iloc[-1] ** (1 / yrs) - 1)
    vol = float(mret.std() * np.sqrt(12))
    sh = float(mret.mean() / (mret.std() + 1e-12) * np.sqrt(12))
    mdd = float((nav / nav.cummax() - 1).min())
    hit = float((mret > 0).mean())
    return dict(label=label, n=len(mret), cagr=cagr, vol=vol, sharpe=sh,
                mdd=mdd, hit=hit, tot=float(nav.iloc[-1] - 1))


def run(wide, sma_n, label, fee_bp=0.0, trim=0.0):
    m = wide.resample("ME").last()
    mret = m.pct_change()
    if sma_n and sma_n > 0:
        sma = m.rolling(sma_n).mean()
        mask = (m > sma).shift(1)             # 上月末在均线之上 → 本月持有
    else:
        mask = pd.DataFrame(True, index=mret.index, columns=mret.columns)
    active = mask & mret.notna()

    def rowmean(r):
        v = r.dropna().values
        if len(v) == 0:
            return 0.0
        if trim <= 0 or len(v) < 12:
            return float(np.mean(v))
        k = int(len(v) * trim)
        v = np.sort(v)[k:len(v) - k]
        return float(np.mean(v))

    port = mret.where(active).apply(rowmean, axis=1)
    n_active = active.sum(axis=1)
    # 粗略换手: 每月活跃集合变化比例 × 名义
    turn = (active.astype(int).diff().abs().sum(axis=1)
            / n_active.replace(0, np.nan)).fillna(0).clip(0, 1)
    cost = turn * fee_bp / 1e4
    res = perf(port - cost, label)
    if res:
        res["cash"] = float((n_active == 0).mean())
        res["n_act"] = float(n_active.mean())
        res["turn_yr"] = float(turn.sum() / max(len(turn) / 12, 1e-9))
    return res


def main():
    ap = argparse.ArgumentParser(description="长期资产 sleeve 可行性体检")
    # ⚠️ 2026-09-14 分库: 美股现货表已随币安数据迁至 binance_tradifi.db
    ap.add_argument("--db", default="binance_tradifi.db")
    ap.add_argument("--table", default="ohlcv_us_1d")
    ap.add_argument("--min-bars", type=int, default=1000)
    ap.add_argument("--sma", type=int, default=10, help="趋势过滤均线(月)")
    ap.add_argument("--fee-bp", type=float, default=2.65,
                    help="现货一次性买卖成本 bp (只在换仓时计, 不按年计)")
    args = ap.parse_args()

    wide, n_raw = load_daily(args.db, args.table, args.min_bars)
    print("=" * 96)
    print("凛冬堡 · 长期资产 sleeve 可行性体检")
    print("=" * 96)
    print(f"  数据: {args.db}.{args.table} | 原始 {n_raw} 根 → 合格标的 {wide.shape[1]} 只 | "
          f"跨度 {wide.index.min().date()} → {wide.index.max().date()}")
    print(f"  ⭐口径: **现货** (无资金费 / 无强平 / 无滚动成本) | 再平衡: 月度 | "
          f"趋势过滤: {args.sma} 月均线")
    print(f"  成本: {args.fee_bp}bp ×换手 (现货一次性买卖, 只在换仓时发生)")

    rows = []
    rows.append(run(wide, 0, "① 全池等权 · 无过滤", args.fee_bp))
    rows.append(run(wide, args.sma, f"② 全池等权 · {args.sma}月线过滤", args.fee_bp))
    rows.append(run(wide, 0, "③ 截尾等权 · 无过滤(去尾部10%)", args.fee_bp, trim=0.10))
    # 稳健性: 不同均线
    for k in sorted({3, 6, 12, 20} - {args.sma}):
        r = run(wide, k, f"   {k}月线过滤", args.fee_bp)
        if r:
            rows.append(r)

    print("\n" + "-" * 96)
    print(f"  {'变体':<24} {'月数':>5} {'年化':>9} {'波动':>9} {'Sharpe':>8} "
          f"{'MDD':>9} {'胜率':>7} {'空仓':>7} {'年换手':>8}")
    print("  " + "-" * 92)
    for r in rows:
        if not r:
            continue
        print(f"  {r['label']:<24} {r['n']:>5} {r['cagr']:>+8.1%} {r['vol']:>8.1%} "
              f"{r['sharpe']:>8.2f} {r['mdd']:>+8.1%} {r['hit']:>7.1%} "
              f"{r.get('cash', np.nan):>7.1%} {r.get('turn_yr', np.nan):>8.2f}")

    # 离散度: 单标的年化分布 (存活偏差量级 + 选错标的代价)
    m = wide.resample("ME").last()
    mret = m.pct_change().dropna(how="all")
    yrs = len(mret) / 12.0
    sym_cagr = ((1 + mret).prod() ** (1 / yrs) - 1).dropna()
    print("\n" + "-" * 96)
    print("  池内单标的年化分布（离散度 = 选错标的的代价 + 存活偏差量级）")
    print("  " + "-" * 92)
    qs = sym_cagr.quantile([0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0])
    nm = {0: "最差", 0.1: "P10 ", 0.25: "P25 ", 0.5: "中位", 0.75: "P75 ", 0.9: "P90 ",
          1.0: "最好"}
    print("  " + "  ".join(f"{nm[i]}:{v:+.0%}" for i, v in qs.items()))
    print(f"  等权组合(无过滤)年化 {rows[0]['cagr']:+.1%} vs 中位单标的 {qs[0.5]:+.1%} "
          f"→ 等权贡献 {rows[0]['cagr'] - qs[0.5]:+.1%}")

    print("\n" + "=" * 96)
    print("⚠️ 存活偏差: 本池是「2026 年仍上市」的 93 只 AI/半导体股 → 绝对年化被高估。")
    print("   正确读法 = 看**变体间相对差异**(过滤 vs 无过滤 / 不同均线), 而非绝对水平。")
    print("=" * 96)
    return 0


if __name__ == "__main__":
    sys.exit(main())
