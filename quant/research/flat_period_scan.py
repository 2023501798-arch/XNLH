#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Flat Period Scan — 低波动 "平齐期" 扫描与活跃度分级
=====================================================
用途: 识别"价格平齐 / 低波动 / 低成交"的区间, 判断其对策略的含义。

动机 (2026-09-11 用户观察):
  HL 的 xyz:SNDKUSD 在 2026-08-28~31 出现一段"价格平齐、波动很低但很稳"的区间。
  需要区分两类低波动期:
    A. **有成交的低波动期** → 挂单(做市)策略的理想场景 (来回成交赚价差)
    B. **无成交的低波动期** (周末/休市/僵尸) → 不应交易 (挂单也没对手方)

方法: 逐日计算 振幅 / 位移 / 效率比 ER / 成交量, 按"活跃度"分级并输出明细。

只读连接 (mode=ro)。

用法:
  python quant/research/flat_period_scan.py --symbol XYZ-SNDK \
      --start 2026-08-25 --end 2026-09-02
  python quant/research/flat_period_scan.py --symbol XYZ-SNDK --bars   # 附逐 bar 明细
  python quant/research/flat_period_scan.py --universe                 # 全标的活跃度分布
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
_QUANT_DIR = _HERE.parent
for p in [str(_QUANT_DIR), str(_HERE)]:
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_DB = _QUANT_DIR / "data" / "hyperliquid_1h.db"


def load_bars(db, symbol, start=None, end=None):
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        q = ("SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
             "WHERE symbol=? ")
        params = [symbol]
        if start:
            q += "AND ts >= ? "
            params.append(start)
        if end:
            q += "AND ts <= ? "
            params.append(end)
        q += "ORDER BY ts"
        df = pd.read_sql(q, conn, params=params)
    finally:
        conn.close()
    if not df.empty:
        df["ts"] = pd.to_datetime(df["ts"])
    return df


def daily_stats(df, sym):
    df = df.copy()
    df["date"] = df["ts"].dt.date
    g = df.groupby("date")
    d = pd.DataFrame({
        "open": g["open"].first(),
        "close": g["close"].last(),
        "high": g["high"].max(),
        "low": g["low"].min(),
        "vol": g["volume"].sum(),
        "bars": g["close"].size(),
    })
    d["disp"] = (d["close"] - d["open"]) / (d["open"] + 1e-12)
    d["amp"] = (d["high"] - d["low"]) / (d["open"] + 1e-12)
    d["er"] = d["disp"].abs() / (d["amp"] + 1e-12)
    d["vol_ma20"] = d["vol"].rolling(20, min_periods=5).mean().shift(1)
    d["vol_ratio"] = d["vol"] / (d["vol_ma20"] + 1e-12)
    d["dow"] = pd.to_datetime(d.index).dayofweek      # 0=Mon .. 6=Sun
    d["sym"] = sym
    return d


def grade(row, amp_flat=0.010, vol_dead=0.15):
    """活跃度分级
    - 僵尸期: 成交量 < 20日均量的 15% (周末/休市)
    - 平齐期: 振幅 < 1% 且非僵尸
    - 其他: 正常
    """
    if np.isfinite(row["vol_ratio"]) and row["vol_ratio"] < vol_dead:
        return "僵尸(无成交)"
    if row["amp"] < amp_flat:
        return "平齐(低波动)"
    return "正常"


def main():
    ap = argparse.ArgumentParser(description="低波动平齐期扫描")
    ap.add_argument("--db", type=str, default=str(DEFAULT_DB))
    ap.add_argument("--symbol", type=str, default="XYZ-SNDK")
    ap.add_argument("--start", type=str, default=None)
    ap.add_argument("--end", type=str, default=None)
    ap.add_argument("--bars", action="store_true", help="附逐 bar 明细")
    ap.add_argument("--universe", action="store_true", help="全标的活跃度分布")
    args = ap.parse_args()

    db = Path(args.db)
    if not db.exists():
        print(f"❌ 数据库不存在: {db}")
        sys.exit(1)

    print("🔬 Flat Period Scan — 低波动平齐期扫描")
    print(f"  数据源: {db}")

    if args.universe:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            syms = pd.read_sql(
                "SELECT symbol, COUNT(*) n FROM ohlcv_1h GROUP BY symbol", conn)
            syms = [s for s in syms[syms["n"] >= 1500]["symbol"]
                    if str(s).startswith("XYZ-")]
        finally:
            conn.close()
        print(f"  XYZ 标的: {len(syms)} 个\n")
        allg = []
        for s in syms:
            d = daily_stats(load_bars(db, s), s)
            if d.empty:
                continue
            d["grade"] = d.apply(grade, axis=1)
            allg.append(d)
        if not allg:
            print("❌ 无数据")
            sys.exit(1)
        A = pd.concat(allg)
        print("=" * 78)
        print("全 XYZ 标的: 日级活跃度分布")
        print("=" * 78)
        g = A.groupby("grade").agg(
            days=("grade", "size"), 平均振幅=("amp", "mean"),
            平均ER=("er", "mean"), 平均量比=("vol_ratio", "mean"))
        g["占比"] = g["days"] / len(A)
        print(f"  {'分级':<14} {'天数':>6} {'占比':>7} {'平均振幅':>9} {'平均ER':>8} {'平均量比':>9}")
        for k, r in g.iterrows():
            print(f"  {k:<14} {int(r['days']):>6} {r['占比']:>6.1%} "
                  f"{r['平均振幅']:>9.3%} {r['平均ER']:>8.2f} {r['平均量比']:>9.2f}")
        print(f"\n  合计: {len(A)} 标的日 ({A['sym'].nunique()} 标的)")
        # 与 regime 标签的交叉
        print(f"\n  按星期: 僵尸期分布")
        dead = A[A["grade"].str.startswith("僵尸")]
        if len(dead):
            vc = dead["dow"].value_counts().sort_index()
            names = {0: "周一", 1: "周二", 2: "周三", 3: "周四", 4: "周五", 5: "周六", 6: "周日"}
            for k, v in vc.items():
                print(f"    {names.get(k, k)}: {v} 天")
        return

    df = load_bars(db, args.symbol, args.start, args.end)
    if df.empty:
        print(f"❌ {args.symbol} 无数据")
        sys.exit(1)
    print(f"  标的: {args.symbol}  {df['ts'].min()} ~ {df['ts'].max()}  "
          f"({len(df)} bars)")

    d = daily_stats(df, args.symbol)
    d["grade"] = d.apply(grade, axis=1)

    print("\n" + "=" * 92)
    print("逐日统计 (振幅=日内波幅/开盘, ER=效率比, 量比=当日量/20日均量)")
    print("=" * 92)
    print(f"  {'日期':<12} {'星期':<4} {'收盘':>8} {'位移':>8} {'振幅':>8} "
          f"{'ER':>6} {'量比':>7}  {'分级'}")
    print("  " + "-" * 86)
    names = {0: "一", 1: "二", 2: "三", 3: "四", 4: "五", 5: "六", 6: "日"}
    for dt, r in d.iterrows():
        flag = {"平齐(低波动)": "◀ 平齐", "僵尸(无成交)": "◀ 僵尸"}.get(r["grade"], "")
        print(f"  {str(dt):<12} {names.get(r['dow'], '?'):<4} {r['close']:>8.2f} "
              f"{r['disp']:>+7.2%} {r['amp']:>8.3%} {r['er']:>6.2f} "
              f"{r['vol_ratio']:>7.2f}  {r['grade']:<12}{flag}")

    # 汇总
    print("\n" + "=" * 92)
    print("分级汇总")
    print("=" * 92)
    g = d.groupby("grade").agg(days=("amp", "size"), 平均振幅=("amp", "mean"),
                               平均ER=("er", "mean"), 平均量比=("vol_ratio", "mean"))
    for k, r in g.iterrows():
        print(f"  {k:<14} {int(r['days']):>4} 天 | 平均振幅 {r['平均振幅']:>7.3%} | "
              f"平均ER {r['平均ER']:>5.2f} | 平均量比 {r['平均量比']:>6.2f}")

    if args.bars:
        print("\n" + "=" * 92)
        print("逐 bar 明细")
        print("=" * 92)
        print(f"  {'ts':<20} {'开':>8} {'高':>8} {'低':>8} {'收':>8} {'量':>10}")
        for _, r in df.iterrows():
            print(f"  {str(r['ts']):<20} {r['open']:>8.2f} {r['high']:>8.2f} "
                  f"{r['low']:>8.2f} {r['close']:>8.2f} {r['volume']:>10.1f}")


if __name__ == "__main__":
    main()
