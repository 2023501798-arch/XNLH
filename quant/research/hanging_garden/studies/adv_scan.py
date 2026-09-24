#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
空中花园 · 真实日均成交额扫描 (adv_scan)
=========================================
修正一个口径错误：早先用 `hl_meta.json` 的 `day_ntl_vlm` 排序候选池，
但那个快照取自**周日**（流动性冰点），会把池子严重低估。

本工具改从本地 `hyperliquid_1h.db`（35+ 天真实 1H K 线）按**会话窗**聚合，
切分「工作日 / 周末 / 法定假日」，算出真实 ADV。

口径：
  - 单 bar 名义额 = close × volume
  - 只累加**该标的所属会话窗**内的小时 bar（US: UTC 13-20 / KR: UTC 0-7）
  - 假日按 `quant/config/market_calendar.py` 的官方休市表剔除
  - ADV = 工作日（剔除假日后）会话窗名义额 的日均

只读本地库，零网络 I/O。

用法:
    python3 quant/research/hanging_garden/studies/adv_scan.py
    python3 quant/research/hanging_garden/studies/adv_scan.py --min-adv 1000000
    python3 quant/research/hanging_garden/studies/adv_scan.py --json-out _adv.json
"""
import argparse
import json
import sqlite3
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_QUANT = _HERE.parents[2]
for _p in (str(_QUANT), str(_QUANT.parent)):
    if _p not in sys.path:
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

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DB = _QUANT / "data" / "hyperliquid_1h.db"
SESSIONS = {"US": (13, 20), "KR": (0, 7), "24_7": (0, 24)}

try:
    from config.market_calendar import KR_HOLIDAYS_2026, US_HOLIDAYS_2026
except Exception:                                           # noqa: BLE001
    KR_HOLIDAYS_2026, US_HOLIDAYS_2026 = {}, {}


def session_of(base: str) -> str:
    try:
        from trading.signal_builder import classify_session
        s = classify_session(base)
        return s if s in SESSIONS else "US"
    except Exception:                                       # noqa: BLE001
        return "US"


def main() -> int:
    ap = argparse.ArgumentParser(description="真实工作日 ADV 扫描 (只读本地库)")
    ap.add_argument("--min-adv", type=float, default=0.0, help="工作日 ADV 下限 (USD)")
    ap.add_argument("--equity-only", action="store_true",
                    help="剔除商品/外汇/指数, 只看股票类 (复用 universe_scan 的 NON_EQUITY)")
    ap.add_argument("--json-out", default=None, help="落盘 JSON 路径")
    args = ap.parse_args()

    non_equity = set()
    if args.equity_only:
        try:
            from universe_scan import NON_EQUITY
            non_equity = NON_EQUITY
        except Exception:                                   # noqa: BLE001
            print("  [WARN] 无法导入 NON_EQUITY, 未过滤")

    if not DB.exists():
        print(f"FATAL: {DB} 不存在")
        return 1

    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT symbol, ts, close, volume FROM ohlcv_1h "
        "WHERE symbol LIKE 'XYZ-%' ORDER BY symbol, ts").fetchall()
    con.close()

    # symbol -> date -> session-window notional
    per_sym = defaultdict(lambda: defaultdict(float))
    for sym, ts, close, vol in rows:
        if close is None or vol is None:
            continue
        try:
            dt = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        base = sym.replace("XYZ-", "")
        sess = session_of(base)
        lo, hi = SESSIONS[sess]
        if not (lo <= dt.hour < hi):
            continue
        per_sym[base][dt.date()] += close * vol

    if not per_sym:
        print("FATAL: 无数据")
        return 1

    out = []
    for base, by_date in per_sym.items():
        sess = session_of(base)
        hol = KR_HOLIDAYS_2026 if sess == "KR" else US_HOLIDAYS_2026
        wd, we, hd = [], [], []
        for d, ntl in by_date.items():
            if d in hol:
                hd.append(ntl)
            elif d.weekday() >= 5:
                we.append(ntl)
            else:
                wd.append(ntl)
        if not wd:
            continue
        adv_wd = sum(wd) / len(wd)
        adv_we = (sum(we) / len(we)) if we else 0.0
        out.append({
            "symbol": base, "session": sess,
            "adv_weekday": adv_wd, "adv_weekend": adv_we,
            "n_weekday": len(wd), "n_weekend": len(we), "n_holiday": len(hd),
            "weekend_ratio": (adv_we / adv_wd) if adv_wd else 0.0,
            "adv_holiday": (sum(hd) / len(hd)) if hd else 0.0,
        })

    out.sort(key=lambda r: -r["adv_weekday"])
    if non_equity:
        out = [r for r in out if r["symbol"] not in non_equity]
    span = sorted({d for m in per_sym.values() for d in m})
    print("=" * 100)
    print("  空中花园 · 真实工作日 ADV 扫描（本地 hyperliquid_1h.db）")
    print(f"  样本 {len(rows):,} 根 1H bar | 日期跨度 {span[0]} → {span[-1]} "
          f"（{len(span)} 个自然日）| {len(out)} 只 xyz 标的")
    print("=" * 100)

    show = [r for r in out if r["adv_weekday"] >= args.min_adv]
    print(f"  {'标的':<10}{'会话':<6}{'工作日ADV':>15}{'周末ADV':>15}{'周末占比':>10}"
          f"{'假日ADV':>13}{'工作日n':>8}")
    print("  " + "-" * 88)
    for r in show:
        print(f"  {r['symbol']:<10}{r['session']:<6}{r['adv_weekday']:>15,.0f}"
              f"{r['adv_weekend']:>15,.0f}{r['weekend_ratio']*100:>9.1f}%"
              f"{r['adv_holiday']:>13,.0f}{r['n_weekday']:>8}")
    print("  " + "-" * 88)

    for gate, label in ((10_000_000, "千万级"), (1_000_000, "百万级"),
                        (500_000, "50万级"), (100_000, "10万级")):
        n = sum(1 for r in out if r["adv_weekday"] >= gate)
        print(f"  工作日 ADV >= ${gate:>11,.0f} ({label}): {n:>3} 只")
    if out:
        med = sorted(r["weekend_ratio"] for r in out)
        print(f"  周末/工作日 成交额比 中位数: {med[len(med)//2]*100:.1f}%"
              f"  ← 周末快照会低估流动性多少")
    print()

    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  已落盘: {args.json_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
