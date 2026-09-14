#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 外部现货数据清洗器 (spot_clean)
==========================================
**检查语义移植自** `quant/data/data_cleaner.py`（生产管道，本沙盒**只读不调用**）：
  重复时间戳 / 时间单调 / 缺口 / 零负价 / **单期跳变 >30%（疑似拆股）** /
  OHLC 逻辑违规 / 时间戳格式

**外加外部数据特有的两项**（生产清洗器没有，因为币安数据不会有）：
  - ⭐ **拆股识别**：未复权价里的拆股会造出**假暴跌**（NVDA 10:1 → 单期 −90%），
    必须识别出来，否则 **MDD 被系统性夸大**
  - ⭐ **极端收益离群**：某标的的单期收益大到污染等权均值（曾导致组合年化 `+inf`）

**两种模式**
  --audit   只体检, 出报告 (不写文件)
  --clean   产出清洗后数据集 → data/hl_spot/clean/{name}.csv

⚠️ **本脚本不修拆股**（无法从价格本身可靠区分"拆股"与"真暴跌"）。
   正确修法是**重新抓复权价**（Yahoo `adjclose`）—— 见 `sleeve_universe_fetch.py`。
   本脚本的职责是**把问题量化出来**，并标记受影响标的。

用法:
  python quant/research/lindongbao/spot_clean.py --audit
  python quant/research/lindongbao/spot_clean.py --clean
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
RAW = _HERE / "data" / "hl_spot" / "raw"
CLEAN = _HERE / "data" / "hl_spot" / "clean"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

JUMP = 0.30            # 单期跳变阈值 (与生产清洗器一致)
EXTREME = 5.0          # 单期收益 > +500% 视为离群 (污染等权均值)
SPLIT_TOL = 0.06       # 拆股比例容差 (比值接近整数倍 ±6%)


def is_crypto(name: str) -> bool:
    return "-" not in name          # 无前缀 = 加密永续


def load(fp):
    d = pd.read_csv(fp, parse_dates=["date"])
    return d


def check(name, d):
    """返回 (issues dict, 明细 list)"""
    iss, detail = {}, []
    if d.empty:
        return {"empty": 1}, detail
    gran = d["date"].diff().dt.days.median() or 1
    # 1 重复
    dup = int(d["date"].duplicated().sum())
    if dup:
        iss["重复时间戳"] = dup
    # 2 单调
    if not d["date"].is_monotonic_increasing:
        iss["时间非单调"] = 1
    # 3 缺口 (>4× 中位间隔, 按粒度自适应)
    gap = d["date"].diff().dt.days
    nb = int((gap > 4 * gran).sum())
    if nb:
        iss["缺口"] = nb
    # 4 零负价
    bad = int((d[["open", "high", "low", "close"]] <= 0).any(axis=1).sum())
    if bad:
        iss["零/负价"] = bad
    # 5 OHLC 逻辑 —— ⚠️ 用 adjclose 时 close 已复权而 O/H/L 未复权,
    #   两者不同源 → 此检查必然误报, 故复权数据跳过 (分析只用 close)
    adjusted = ("raw_close" in d.columns and not d["close"].equals(d["raw_close"]))
    if not adjusted:
        vo = int(((d["high"] < d["low"]) | (d["high"] < d["open"]) |
                  (d["high"] < d["close"]) | (d["low"] > d["open"]) |
                  (d["low"] > d["close"])).sum())
        if vo:
            iss["OHLC违规"] = vo
    # 6 单期跳变 (疑似拆股)
    r = d["close"].pct_change()
    jm = r.abs() > JUMP
    if jm.any():
        iss["跳变>30%"] = int(jm.sum())
        for i in d.index[jm][:6]:
            ratio = d["close"].iloc[i] / d["close"].iloc[i - 1]
            inv = 1 / ratio if ratio else np.nan
            near = None
            for k in (2, 3, 4, 5, 7, 10, 20):
                if abs(ratio - k) / k < SPLIT_TOL:
                    near = f"≈{k}:1 正向拆股"
                    break
                if abs(inv - k) / k < SPLIT_TOL:
                    near = f"≈1:{k} 反向拆股"
                    break
            detail.append((str(d["date"].iloc[i].date()), f"{(ratio - 1) * 100:+.0f}%",
                           near or "真暴跌?"))
    # 7 极端收益 (污染等权均值的那种)
    ex = int((r > EXTREME).sum())
    if ex:
        iss["极端收益>500%"] = ex
    return iss, detail


def main():
    ap = argparse.ArgumentParser(description="外部现货数据清洗")
    ap.add_argument("--audit", action="store_true")
    ap.add_argument("--clean", action="store_true")
    ap.add_argument("--only", default="", help="只看这些标的 (逗号分隔)")
    ap.add_argument("--sub", default="raw10y",
                    help="分片子目录 (默认 raw10y=10年日线复权; raw 已作废见 _deprecated/)")
    args = ap.parse_args()
    if not (args.audit or args.clean):
        print("请指定 --audit 或 --clean")
        return 0
    global RAW
    RAW = _HERE / "data" / "hl_spot" / args.sub
    fps = sorted(RAW.glob("*.csv"))
    if not fps:
        print(f"无分片: {RAW}")
        return 1

    rows, split_assets, extreme_assets, ohlc_assets = [], [], [], []
    n_ok = 0
    for fp in fps:
        name = fp.stem
        d = load(fp)
        iss, detail = check(name, d)
        rows.append((name, len(d), iss))
        if not iss:
            n_ok += 1
        if "跳变>30%" in iss:
            split_assets.append((name, iss["跳变>30%"], detail))
        if "极端收益>500%" in iss:
            extreme_assets.append((name, iss["极端收益>500%"]))
        if "OHLC违规" in iss or "零/负价" in iss:
            ohlc_assets.append((name, iss))

    if args.only:
        want = {s.strip() for s in args.only.split(",") if s.strip()}
        print("=" * 100)
        print("定向体检: " + ", ".join(sorted(want)))
        print("=" * 100)
        for fp in fps:
            if fp.stem not in want:
                continue
            d = load(fp)
            iss, detail = check(fp.stem, d)
            r = d["close"].pct_change()
            print(f"\n{fp.stem}  {len(d)} 根  {d['date'].iloc[0].date()} → "
                  f"{d['date'].iloc[-1].date()}")
            print(f"  问题: {iss if iss else '无'}")
            for a, b, c in detail:
                print(f"    {a}  {b:>8}  {c}")
            # R07: 净值曲线必须含初始 1.0, 否则首期亏损漏计进 MDD
            eq = np.insert((1 + r.fillna(0).values).cumprod(), 0, 1.0)
            eq = pd.Series(eq)
            print(f"  未复权: 累计 {eq.iloc[-1] - 1:+.0%} | "
                  f"MDD {(eq / eq.cummax() - 1).min():+.1%}")
            rr = r[abs(r) <= JUMP].fillna(0)          # 粗暴剔除大跳变后再看
            eq2 = pd.Series(np.insert((1 + rr.values).cumprod(), 0, 1.0))
            print(f"  剔大跳变后: 累计 {eq2.iloc[-1] - 1:+.0%} | "
                  f"MDD {(eq2 / eq2.cummax() - 1).min():+.1%}")
        return 0

    print("=" * 100)
    print("外部现货数据 · 体质报告")
    print("=" * 100)
    print(f"  分片 {len(fps)} 个 | 完全无问题 {n_ok} | 有问题 {len(fps) - n_ok}")

    print("\n【1】问题分布")
    cnt = {}
    for _, _, iss in rows:
        for k in iss:
            cnt[k] = cnt.get(k, 0) + 1
    for k, v in sorted(cnt.items(), key=lambda kv: -kv[1]):
        print(f"  {k:<16} {v:>4} 个标的")

    print(f"\n【2】⭐ 疑似拆股/跳变（{len(split_assets)} 个标的）—— 这才是最要命的")
    print("    未复权价里的拆股 = 假暴跌 → **MDD 被系统性夸大**")
    print(f"    {'标的':<16}{'跳变数':>7}   最近几处")
    for name, n, detail in sorted(split_assets, key=lambda x: -x[1])[:14]:
        ds = "; ".join(f"{a} {b} {c}" for a, b, c in detail[:3])
        print(f"    {name:<16}{n:>7}   {ds[:88]}")

    print(f"\n【3】极端收益（污染等权均值, 曾致组合年化 +inf）: {len(extreme_assets)} 个")
    for name, n in sorted(extreme_assets, key=lambda x: -x[1])[:10]:
        print(f"    {name:<16}{n:>4} 次")

    if ohlc_assets:
        print(f"\n【4】OHLC/价格异常: {len(ohlc_assets)} 个")
        for name, iss in ohlc_assets[:8]:
            print(f"    {name:<16}{iss}")

    if args.clean:
        CLEAN.mkdir(parents=True, exist_ok=True)
        kept = 0
        for fp in fps:
            d = load(fp)
            d = (d.drop_duplicates("date").sort_values("date")
                 .query("close > 0 and open > 0 and high > 0 and low > 0")
                 .reset_index(drop=True))
            # OHLC 逻辑修复: 夹到合法范围
            hi = d[["open", "high", "low", "close"]].max(axis=1)
            lo = d[["open", "high", "low", "close"]].min(axis=1)
            d["high"], d["low"] = hi, lo
            if len(d) >= 24:
                d.to_csv(CLEAN / fp.name, index=False)
                kept += 1
        print(f"\n已写入清洗集: {CLEAN}  ({kept} 个标的)")
        print("⚠️ 注意: 清洗**不含拆股复权** —— 复权需重抓 adjclose, 见模块头注")
    return 0


if __name__ == "__main__":
    sys.exit(main())
