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
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

_HERE = Path(__file__).resolve().parent
_QUANT = _HERE.parents[1]
OUT_DIR = _HERE / "data" / "hl_spot"
OUT_CSV = OUT_DIR / "hl_universe_spot.csv"
OUT_RAW = OUT_DIR / "raw"          # ⚠️ 已作废 (未复权/降采样) → 已隔离到 _deprecated/
OUT_RAW10 = OUT_DIR / "raw10y"     # ⭐ 近 10 年 **日线 + 复权** 口径 (推荐用它做分析)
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


def yahoo_daily(ticker, rng="max", interval="1d", p1=None, p2=None, adj=False):
    """单次请求。注意: range=max 会被 Yahoo **静默降采样**(长历史给季线/月线),
    要真日线必须用近期窗口 (period1/period2) —— 实测 10 年窗口给日线。

    adj=True 时用 **adjclose**(拆股+分红复权) 作为 close, 原始价存 raw_close
    —— 这是修掉"拆股假暴跌"的正确方法。"""
    params = {"interval": interval}
    if adj:
        params["events"] = "div,splits"
    if p1 is not None and p2 is not None:
        params["period1"], params["period2"] = int(p1), int(p2)
    else:
        params["range"] = rng
    qs = urllib.parse.urlencode(params)
    js, last_err = None, None
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        u = f"https://{host}/v8/finance/chart/{urllib.parse.quote(ticker)}?{qs}"
        try:
            req = urllib.request.Request(u, headers=UA)
            with urllib.request.urlopen(req, timeout=25) as r:
                js = json.loads(r.read())
            break
        except Exception as e:            # 换主机重试 (query1 被限流时 query2 常可救)
            last_err = e
            if host == "query2.finance.yahoo.com":
                raise
            time.sleep(1.0)
    if js is None:
        raise last_err or RuntimeError("yahoo: 无响应")
    res = (js.get("chart") or {}).get("result") or []
    if not res:
        return None
    ts = res[0].get("timestamp") or []
    if not ts:
        return None
    n = len(ts)
    q = (res[0].get("indicators", {}).get("quote") or [{}])[0]
    ac = ((res[0].get("indicators", {}).get("adjclose") or [{}])[0]).get("adjclose")

    def col(k):
        v = q.get(k)
        return v if isinstance(v, list) and len(v) == n else [None] * n

    df = pd.DataFrame({
        "date": pd.to_datetime(ts, unit="s", utc=True).tz_localize(None).normalize(),
        "open": col("open"), "high": col("high"), "low": col("low"),
        "close": col("close"), "volume": col("volume"),
    })
    df["raw_close"] = df["close"]
    if adj and isinstance(ac, list) and len(ac) == n:
        df["close"] = ac
    return df.dropna(subset=["close"]).drop_duplicates("date")


def fetch_recent(ticker, years=10, adj=True):
    """近 N 年 **日线 + 复权价** —— 单次请求 (10 年窗口 Yahoo 不降采样)"""
    now = int(datetime.now(timezone.utc).timestamp())
    p1 = now - int(years * 365.25 * 86400)
    return yahoo_daily(ticker, p1=p1, p2=now, interval="1d", adj=adj)


def fetch_chunked(ticker, start_year=1990, chunk_years=5, sleep=1.5, log=print):
    """分段拉真日线 (period1/period2 逐窗口), 每段之间 sleep → 慢速不触发风控"""
    now = int(datetime.now(timezone.utc).timestamp())
    cur = datetime(start_year, 1, 1, tzinfo=timezone.utc)
    parts, n_chunk = [], 0
    while cur.timestamp() < now:
        nxt = min(datetime(cur.year + chunk_years, 1, 1, tzinfo=timezone.utc),
                  datetime.fromtimestamp(now, tz=timezone.utc))
        try:
            d = yahoo_daily(ticker, p1=int(cur.timestamp()), p2=int(nxt.timestamp()))
            if d is not None and not d.empty:
                parts.append(d)
        except Exception as e:
            log(f"    段 {cur.year} 失败 {type(e).__name__}")
        n_chunk += 1
        cur = nxt
        time.sleep(sleep)
    if not parts:
        return None
    out = pd.concat(parts, ignore_index=True).drop_duplicates("date").sort_values("date")
    return out.reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser(description="HL 可执行宇宙 × 外部现货")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--sleep", type=float, default=0.6, help="每次请求间隔(防风控)")
    ap.add_argument("--range", default="max", help="Yahoo range (max 会被**静默降采样**)")
    ap.add_argument("--interval", default="1d")
    ap.add_argument("--daily", action="store_true",
                    help="真日线: period1/period2 分段拉 (慢, 但不用被降采样)")
    ap.add_argument("--recent", type=float, default=10,
                    help="⭐ 近 N 年 日线+复权 口径 (写 raw10y/) —— **默认 10**, 这是唯一可信口径")
    ap.add_argument("--legacy-range-max", action="store_true",
                    help="⚠️ 已作废: 用 range=max (未复权 + 静默降采样, 勿用于结论)")
    ap.add_argument("--no-adj", action="store_true", help="--recent 时用未复权价")
    ap.add_argument("--chunk-years", type=int, default=5, help="--daily 的分段跨度")
    ap.add_argument("--start-year", type=int, default=1990)
    ap.add_argument("--only", default="", help="只抓这些 (逗号分隔, HL名或Yahoo名) —— 小批量")
    ap.add_argument("--max", type=int, default=0, help="最多抓几个 (0=不限)")
    ap.add_argument("--retry", type=int, default=3)
    ap.add_argument("--force", action="store_true", help="重抓已有分片")
    args = ap.parse_args()

    if args.legacy_range_max:
        args.recent = 0          # 显式回退到已作废口径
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
        parts = []
        for p in sorted(OUT_RAW.glob("*.csv")):        # 优先读分片(抓取中也能看)
            try:
                parts.append(pd.read_csv(p, parse_dates=["date"]))
            except Exception:
                continue
        if not parts and OUT_CSV.exists():
            parts.append(pd.read_csv(OUT_CSV, parse_dates=["date"]))
        if not parts:
            print("缓存不存在, 先跑 --fetch")
            return 1
        c = pd.concat(parts, ignore_index=True)
        g = c.groupby("hl_symbol").agg(n=("close", "size"), a=("date", "min"),
                                       b=("date", "max")).reset_index()
        g["yrs"] = (g["b"] - g["a"]).dt.days / 365.25

        def grp(s):
            for p in ("XYZ-", "MKTS-", "PARA-", "IO-"):
                if s.startswith(p):
                    return p[:-1]
            return "加密/纯名"
        g["组"] = g["hl_symbol"].map(grp)

        print(f"数据目录: {OUT_DIR}")
        print(f"  分片 raw/  {len(parts)} 个 | 汇总 {OUT_CSV.name} "
              f"({'存在' if OUT_CSV.exists() else '未生成'})")
        print(f"  标的 {len(g)} | 行 {len(c)} | 体积 {c.memory_usage(deep=True).sum() / 1e6:.0f} MB(内存)")
        print("\n按组:")
        for k, sub in g.groupby("组"):
            print(f"  {k:<10} {len(sub):>4} 个 | 历史中位 {sub['yrs'].median():>5.1f} 年 "
                  f"| 最长 {sub['yrs'].max():>5.1f} 年")
        print("\n按历史长度 Top 18:")
        for r in g.sort_values("yrs", ascending=False).head(18).itertuples():
            print(f"  {r.hl_symbol:<22}{str(r.a.date()):<12}→{str(r.b.date()):<12}"
                  f" {r.yrs:>5.1f} 年  {r.n:>5} 根")
        print(f"\n历史长度分布: 中位 {g['yrs'].median():.1f} 年 | "
              f">5年 {(g['yrs'] > 5).sum()} | >10年 {(g['yrs'] > 10).sum()} | "
              f">20年 {(g['yrs'] > 20).sum()} | >30年 {(g['yrs'] > 30).sum()}")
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
    if args.only:
        want = {s.strip() for s in args.only.split(",") if s.strip()}
        items = [(h, y) for h, y in items if h in want or y in want]
    if args.max > 0:
        items = items[:args.max]
    print(f"  本次目标 {len(items)} 个 | 模式: {'真日线(分段)' if args.daily else f'range={args.range}'}"
          f" | 间隔 {args.sleep}s")
    rawdir = OUT_RAW10 if args.recent > 0 else OUT_RAW
    rawdir.mkdir(parents=True, exist_ok=True)
    print(f"  输出目录: {rawdir.name}/ | 模式: "
          + (f"近 {args.recent:.0f} 年 日线{'复权' if not args.no_adj else '未复权'}"
             if args.recent > 0 else ("真日线(分段)" if args.daily else f"range={args.range}")))
    for i, (hl, yh) in enumerate(items, 1):
        fp = rawdir / f"{_safe_name(hl)}.csv"
        if fp.exists() and not args.force:
            skipped += 1
            continue
        err = None
        for attempt in range(1, args.retry + 1):
            try:
                if args.recent > 0:
                    df = fetch_recent(yh, args.recent, adj=not args.no_adj)
                elif args.daily:
                    df = fetch_chunked(yh, args.start_year, args.chunk_years,
                                       args.sleep, log=print)
                else:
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
        # 小批量时逐个打印 —— 否则长时间无输出会被空闲超时杀掉 (2026-09-14 教训)
        if len(items) <= 40 or i % 25 == 0 or i == len(items):
            print(f"  [{i}/{len(items)}] {hl:<22}→ {yh:<12} "
                  f"{'OK ' + str(len(df)) if err is None else 'ERR ' + str(err)} "
                  f"| 新增 {done} 跳过 {skipped} 失败 {len(fails)}", flush=True)
        time.sleep(args.sleep)

    parts = []
    for p in sorted(rawdir.glob("*.csv")):
        try:
            parts.append(pd.read_csv(p, parse_dates=["date"]))
        except Exception:
            continue
    if parts:
        all_df = pd.concat(parts, ignore_index=True)
        out_csv = (OUT_DIR / "hl_universe_spot_10y.csv") if args.recent > 0 else OUT_CSV
        all_df.to_csv(out_csv, index=False)
        print(f"\n汇总 {out_csv} ({out_csv.stat().st_size / 1e6:.1f} MB) | "
              f"{all_df['hl_symbol'].nunique()} 标的 / {len(all_df)} 行 "
              f"| 分片 {len(parts)} 个在 {rawdir.name}/")
    if fails:
        print(f"\n未取到 {len(fails)} 个 (可再跑一次补齐): "
              + ", ".join(f"{h}({w})" for h, _, w in fails[:12]) + " ...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
