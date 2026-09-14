#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · HL 可执行宇宙 × 外部现货长历史 (sleeve_universe_fetch)
=================================================================
**目的**：把"事后挑出来的 87 只美股"换成 **HL 上真正能交易的宇宙**，
再从外部数据源拉它们的长历史**现货**日线 → 存活偏差降级为"上市偏差"，且**结果可执行**。

**映射逻辑**
  1. 从 `hyperliquid_1h.db.symbol_universe` 枚举 HL 全部可交易标的（含各 HIP-3 dex 前缀）
  2. 剥前缀 → 候选 Yahoo ticker（`XYZ-NVDA`→`NVDA`，`MKTS-US500`→`^GSPC`…）
     特殊名（指数/商品/外汇/别名）走 `OVERRIDE` 表
  3. **逐个拉取校验**：Yahoo 认得出的才保留（认不出即标 unmapped，不猜）
  4. 缓存到本沙盒 `data/hl_spot/hl_universe_spot.csv`（**不写生产目录**）

**数据源**：Yahoo Finance chart API（Binance 在本机被 451 区域封锁；Yahoo 覆盖股票/ETF/加密/商品/指数/外汇）

用法:
  python quant/research/lindongbao/sleeve_universe_fetch.py --list        # 只看映射
  python quant/research/lindongbao/sleeve_universe_fetch.py --fetch       # 拉取并缓存
  python quant/research/lindongbao/sleeve_universe_fetch.py --report      # 看缓存覆盖
"""
import argparse
import json
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

_HERE = Path(__file__).resolve().parent
_QUANT = _HERE.parents[1]
OUT_DIR = _HERE / "data" / "hl_spot"
OUT_CSV = OUT_DIR / "hl_universe_spot.csv"
OUT_RAW = OUT_DIR / "raw"          # 逐标的分片 (增量/断点续传的关键)
HL_DB = _QUANT / "data" / "hyperliquid_1h.db"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

# 特殊名 → Yahoo ticker (指数/商品/债券/外汇/别名/中概)
OVERRIDE = {
    # 指数 / 宽基
    "SP500": "^GSPC", "XYZ100": "^NDX", "US500": "^GSPC", "USTECH": "^NDX",
    "SMALL2000": "^RUT", "KR200": "^KS200", "US2000": "^RUT",
    # 债券
    "USBOND": "AGG", "10Y": "IEF",
    # 商品
    "GOLD": "GC=F", "SILVER": "SI=F", "PLATINUM": "PL=F",
    "PALLADIUM": "PA=F", "NATGAS": "NG=F", "COPPER": "HG=F", "OIL": "CL=F",
    # 外汇
    "EUR": "EURUSD=X", "GBP": "GBPUSD=X", "JPY": "JPYUSD=X",
    # 韩股
    "HYUNDAI": "005380.KS", "SMSN": "005930.KS", "SKHX": "000660.KS",
    "SKHY": "000660.KS",
    # 别名 (HL 名 → 真实代码)
    "SNDK": "SNDK", "MSTR": "MSTR", "PURRDAT": "PLTR", "QNT": "QNTX",
    "MAGS": "MAGS", "DRAM": "MU", "SONY": "SONY", "SHEIN": "SHEIN",
    # 商品 / 指数别名
    "BRENTOIL": "BZ=F", "OIL": "CL=F", "CL": "CL=F", "WTI": "CL=F",
    # 指数类组合 (无公开现货对应) → 放弃
    "OTHERS": None, "TOTAL2": None, "TOTAL3": None,
    # 非美股上市 / 无对应公众市场 → 明确放弃
    "CXMT": None, "GIGADEV": None, "MINIMAX": None, "ZHIPU": None,
    "UNITREE": None, "CRWV": "CRWV", "SPCX": "SPCX",
}

# 明确不拉的命名空间 (非长期资产 / 无公开现货)
DROP_PREFIX = ("IO-", "PARA-ANSEM", "PARA-BTCD")


def hl_universe():
    con = sqlite3.connect(f"file:{HL_DB}?mode=ro", uri=True)
    rows = list(con.execute(
        "SELECT symbol, total_bars, active FROM symbol_universe"))
    con.close()
    out = {}
    for sym, bars, act in rows:
        base = sym.split("/")[0]
        if not act or base.startswith(DROP_PREFIX):
            continue
        out[base] = int(bars or 0)
    return out


def to_yahoo(base):
    """HL 名 → Yahoo ticker (None = 明确放弃)"""
    if base in OVERRIDE:
        return OVERRIDE[base]
    if "-" in base:
        for pre in ("XYZ-", "MKTS-", "PARA-", "IO-"):
            if base.startswith(pre):
                base = base[len(pre):]
                break
        if base in OVERRIDE:
            return OVERRIDE[base]
        if not base.isalnum() or not (1 <= len(base) <= 10):
            return None
        return base
    # 无前缀 = HL 原生加密永续 → Yahoo 用 <SYM>-USD
    return f"{base}-USD"


def _safe_name(hl: str) -> str:
    return hl.replace("/", "_").replace(":", "_")


def yahoo_daily(ticker, rng="max", interval="1d"):
    u = ("https://query1.finance.yahoo.com/v8/finance/chart/"
         + urllib.parse.quote(ticker) + f"?range={rng}&interval={interval}")
    req = urllib.request.Request(u, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        js = json.loads(r.read())
    res = (js.get("chart") or {}).get("result") or []
    if not res:
        return None
    q = res[0].get("indicators", {}).get("quote") or [{}]
    q = q[0]
    ts = res[0].get("timestamp") or []
    if not ts:
        return None
    df = pd.DataFrame({
        "date": pd.to_datetime(ts, unit="s").normalize(),
        "open": q.get("open", []), "high": q.get("high", []),
        "low": q.get("low", []), "close": q.get("close", []),
        "volume": q.get("volume", []),
    }).dropna(subset=["close"])
    return df


def main():
    ap = argparse.ArgumentParser(description="HL 可执行宇宙 × 外部现货")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--sleep", type=float, default=0.6, help="每次请求间隔(防风控)")
    ap.add_argument("--range", default="max", help="Yahoo range (max/25y/10y…; max 会被降采样)")
    ap.add_argument("--interval", default="1d")
    ap.add_argument("--retry", type=int, default=3)
    ap.add_argument("--force", action="store_true", help="重抓已有分片")
    args = ap.parse_args()

    uni = hl_universe()
    mp = {s: to_yahoo(s) for s in uni}
    ok = {s: t for s, t in mp.items() if t}
    print("=" * 96)
    print(f"HL 可交易宇宙: {len(uni)} 个 → 已映射 {len(ok)} | 明确放弃/无法映射 {len(uni) - len(ok)}")
    print("=" * 96)

    if args.list:
        pref = {}
        for s in ok:
            p = s.split("-")[0] if "-" in s else "(纯名)"
            pref.setdefault(p, []).append(s)
        for p, ss in sorted(pref.items(), key=lambda kv: -len(kv[1])):
            print(f"\n[{p}] {len(ss)} 个")
            print("   " + ", ".join(f"{s}→{mp[s]}" for s in sorted(ss)[:26])
                  + (" ..." if len(ss) > 26 else ""))
        return 0

    if args.report:
        if not OUT_CSV.exists():
            print("缓存不存在, 先跑 --fetch")
            return 1
        c = pd.read_csv(OUT_CSV, parse_dates=["date"])
        g = c.groupby("hl_symbol").agg(n=("close", "size"), a=("date", "min"),
                                       b=("date", "max")).reset_index()
        g["yrs"] = (g["b"] - g["a"]).dt.days / 365.25
        print(f"缓存: {OUT_CSV}  ({OUT_CSV.stat().st_size / 1e6:.1f} MB)")
        print(f"标的 {len(g)} | 行 {len(c)}")
        print("\n按历史长度 Top 25:")
        for r in g.sort_values("yrs", ascending=False).head(25).itertuples():
            print(f"  {r.hl_symbol:<22}{str(r.a.date()):<12}→{str(r.b.date()):<12}"
                  f" {r.yrs:>5.1f} 年  {r.n:>5} 根")
        print(f"\n历史长度分布: 中位 {g['yrs'].median():.1f} 年 | "
              f">10年 {(g['yrs'] > 10).sum()} 个 | >20年 {(g['yrs'] > 20).sum()} 个")
        return 0

    if not args.fetch:
        print("请指定 --list / --fetch / --report")
        return 0

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_RAW.mkdir(parents=True, exist_ok=True)

    # 兼容旧缓存: 若分片目录为空但汇总 CSV 存在 → 拆成分片 (省掉重复抓取)
    if not any(OUT_RAW.glob("*.csv")) and OUT_CSV.exists():
        old = pd.read_csv(OUT_CSV, parse_dates=["date"])
        for hl, g in old.groupby("hl_symbol"):
            g.to_csv(OUT_RAW / f"{_safe_name(str(hl))}.csv", index=False)
        print(f"  已把旧汇总拆成 {old['hl_symbol'].nunique()} 个分片")

    fails, done, skipped = [], 0, 0
    items = sorted(ok.items())
    for i, (hl, yh) in enumerate(items, 1):
        fp = OUT_RAW / f"{_safe_name(hl)}.csv"
        if fp.exists() and not args.force:
            skipped += 1
            continue
        err = None
        for attempt in range(1, args.retry + 1):
            try:
                df = yahoo_daily(yh, args.range, args.interval)
            except Exception as e:
                err = type(e).__name__
                time.sleep(1.5 * attempt)              # 退避重试 (防风控)
                continue
            if df is None or df.empty:
                err = "empty"
                break
            df["hl_symbol"] = hl
            df["yahoo"] = yh
            df.to_csv(fp, index=False)                 # ★ 逐个落盘 = 断点续传
            done += 1
            err = None
            break
        if err:
            fails.append((hl, yh, err))
        if i % 25 == 0 or i == len(items):
            print(f"  [{i}/{len(items)}] 新增 {done} | 跳过 {skipped} | 失败 {len(fails)}")
        time.sleep(args.sleep)

    parts = []
    for p in sorted(OUT_RAW.glob("*.csv")):
        try:
            parts.append(pd.read_csv(p, parse_dates=["date"]))
        except Exception:
            continue
    if parts:
        all_df = pd.concat(parts, ignore_index=True)
        all_df.to_csv(OUT_CSV, index=False)
        print(f"\n汇总 {OUT_CSV} ({OUT_CSV.stat().st_size / 1e6:.1f} MB) | "
              f"{all_df['hl_symbol'].nunique()} 标的 / {len(all_df)} 行 "
              f"| 分片 {len(parts)} 个在 {OUT_RAW.name}/")
    if fails:
        print(f"\n未取到 {len(fails)} 个 (可再跑一次补齐): "
              + ", ".join(f"{h}({w})" for h, _, w in fails[:12]) + " ...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
