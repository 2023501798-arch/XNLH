#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 数据资产全清单 (data_inventory)
==========================================
**把手上所有数据枚举清楚** —— 开任何新课题前先跑这个，避免"重复劳动/用错口径"。

覆盖:
  A. 仓库数据库 `quant/data/*.db` —— 逐库逐表: 行数 / 标的数 / 跨度 / 粒度 / 标的清单
  B. 沙盒数据 `research/lindongbao/data/` —— 逐文件: 行数 / 跨度 / 标的清单
  C. 缺口汇总

用法:
  python quant/research/lindongbao/data_inventory.py              # 全清单
  python quant/research/lindongbao/data_inventory.py --no-symbols # 不列标的
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
_QUANT = _HERE.parents[1]
DATA = _QUANT / "data"
SANDBOX = _HERE / "data"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SYM_COLS = ("symbol", "base_symbol", "base")
TS_COLS = ("ts", "date", "first_ts", "last_bar_ts", "created_at")

# ============================================================================
# 数据血缘注册表 (2026-09-14 逐库查证: 写入方 / 上游 / 风险)
# 查证方法: 全仓 grep 写入方 + 读其模块头注 + URL 常量
# ============================================================================
PROVENANCE = {
    "alpha_os.db": {
        "src": "Binance fapi(TradFi perp) + Hyperliquid(割接后)",
        "writer": "data/master_fetch.py · data/data_cleaner.py · hl/feed_watch.py · scripts/backfill_hl_history.py",
        "note": "生产引擎主库。⚠️ 两种上游并存(见下表); 割接后由 HL 增补",
        "tables": {
            "ohlcv_15m": "Binance fapi  klines 15m (TRADIFI_PERPETUAL)",
            "ohlcv_1h": "Binance fapi → 2026-09-12 割接后 HL feed_watch.candleSnapshot",
            "ohlcv_1d": "Binance fapi  klines 1d",
            "ohlcv_us_1d": "🔴 来源不明! 全仓无写入方 (已复权, 疑早期 vendor/已删脚本)",
            "ohlcv_us_1h": "🔴 来源不明! 同上",
            "shadow_*": "生产 shadow 模块 (空)",
        },
    },
    "hyperliquid_1h.db": {
        "src": "Hyperliquid L1 API (candleSnapshot)",
        "writer": "hl/feed_watch.py (FeedWatcher.sync_candles_to_db)",
        "note": "HL 原生 24/7 行情; symbol_universe 同源",
    },
    "stock_perp.db": {
        "src": "Binance fapi (TRADIFI_PERPETUAL, 1H klines)",
        "writer": "universe/data_refresh.py (refresh_stock_perp)",
        "note": "⚠️ 原更新器 _download_perp_stocks.py 已不存在; 曾冻结于 2026-08-20",
    },
    "crypto_perp.db": {
        "src": "Binance fapi (PERPETUAL 加密)",
        "writer": "data/fetch_crypto_perp.py",
        "note": "🔴 空库 — 脚本注释: 本机被币安地域屏蔽(451), 需在新加坡服务器执行",
    },
    "universe_hl.db": {
        "src": "Hyperliquid",
        "writer": "universe/hyperliquid_selector.py 等 (写入点未逐一命中)",
        "note": "HL 选股宇宙: asset_scores / context_features / rolling_eval / symbols",
    },
    "universe.db": {
        "src": "—", "writer": "universe/registry.py 等",
        "note": "🔴 空库 (0 MB)",
    },
    "trading_log.db": {
        "src": "生产运行时自产",
        "writer": "run_real.py · hl/broker.py · trading/engine.py",
        "note": "订单/成交/净值/事件/信号台账",
    },
    "signal_audit.db": {
        "src": "生产运行时自产", "writer": "hl/signal_auditor.py",
        "note": "信号审计台账",
    },
    "market_summary.db": {
        "src": "生产运行时自产", "writer": "scripts/sync_market_data.py",
        "note": "分钟级摘要",
    },
}

SANDBOX_PROVENANCE = {
    "raw10y": "⭐ Yahoo Finance — `chart API` + `period1/period2` 10 年窗口 + **adjclose(复权)** "
              "| 抓取器 `sleeve_universe_fetch.py --recent 10`",
    "hl_universe_spot_10y.csv": "同上(汇总)",
    "_deprecated": "⚠️ Yahoo `range=max` — 未复权 + 静默降采样 → **结论已作废** (见 INVALID.md)",
}


def as_dt(v):
    """容错解析时间戳 (支持 毫秒整数 / ISO 字符串)"""
    if v is None:
        return None
    if isinstance(v, (int, float, np.integer, np.floating)) and abs(v) > 1e11:
        return pd.Timestamp(int(v), unit="ms")
    try:
        return pd.Timestamp(v)
    except Exception:
        return None


def fmt_ts(v):
    t = as_dt(v)
    return str(t.date()) if t is not None else str(v)[:19]


def chunk_list(xs, per=10, indent="      "):
    xs = [str(x) for x in xs]
    return [indent + " ".join(xs[i:i + per]) for i in range(0, len(xs), per)]


def probe_db(p, show_symbols):
    sz = p.stat().st_size / 1e6
    print(f"\n{'─' * 100}\n[A] {p.name}   {sz:.0f} MB")
    prov = PROVENANCE.get(p.name)
    if prov:
        print(f"    📍 来源: {prov['src']}")
        print(f"    📍 写入: {prov['writer']}")
        if prov.get("note"):
            print(f"    📍 备注: {prov['note']}")
    else:
        print("    📍 来源: ❓ 未登记 — 需查证写入方")
    try:
        con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    except Exception as e:
        print(f"  打不开: {e}")
        return 0, 0
    tables = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    tot_rows = tot_syms = 0
    for t in tables:
        cols = [r[1] for r in con.execute(f"PRAGMA table_info('{t}')")]
        try:
            n = con.execute(f"SELECT COUNT(*) FROM '{t}'").fetchone()[0]
        except Exception:
            n = 0
        symcol = next((c for c in SYM_COLS if c in cols), None)
        tscol = next((c for c in TS_COLS if c in cols), None)
        nsym, span, gran = 0, "", ""
        syms = []
        if symcol:
            syms = [r[0] for r in con.execute(
                f"SELECT DISTINCT {symcol} FROM '{t}' ORDER BY {symcol}")]
            nsym = len(syms)
        if tscol and n:
            try:
                lo, hi = con.execute(
                    f"SELECT MIN({tscol}), MAX({tscol}) FROM '{t}'").fetchone()
                span = f"{fmt_ts(lo)} → {fmt_ts(hi)}"
                t0, t1 = as_dt(lo), as_dt(hi)
                if nsym and t0 is not None and t1 is not None:
                    days = (t1 - t0).days
                    if days < 30:          # 单日快照/台账表 → 粒度无意义
                        gran = "— (快照)"
                    else:
                        gran = f"{n / max(nsym, 1) / (days / 365.25):.0f} 根/标的/年"
            except Exception:
                span = ""
        tot_rows += n
        tot_syms = max(tot_syms, nsym)
        flag = "  ⚠️ 空表" if n == 0 else ""
        print(f"   {t:<24} {n:>10,} 行 | {nsym:>4} 标的 | {span:<26} {gran:<16}{flag}")
        if prov and prov.get("tables", {}).get(t):
            print(f"      📍 上游: {prov['tables'][t]}")
        if show_symbols and syms:
            for line in chunk_list(syms, 10):
                print(line)
    con.close()
    return tot_rows, tot_syms


def probe_sandbox(show_symbols):
    print(f"\n{'─' * 100}\n[B] 沙盒数据 {SANDBOX}")
    if not SANDBOX.exists():
        print("  (无)")
        return

    def show_dir(d, indent="   ", depth=0):
        fps = sorted(d.glob("*.csv"))
        sz = sum(f.stat().st_size for f in fps) / 1e6
        print(f"\n{indent}[{d.name}/]  {len(fps)} 个 csv  {sz:.1f} MB")
        sp = SANDBOX_PROVENANCE.get(d.name)
        if sp:
            print(f"{indent}   📍 来源: {sp}")
        if d.name == "_deprecated":
            print(f"{indent}   ⚠️ 已作废（未复权/降采样）—— 结论不得引用，见 INVALID.md")
            return
        for fp in fps[:5]:
            try:
                x = pd.read_csv(fp, parse_dates=["date"], usecols=["date", "close"])
                print(f"{indent}   {fp.stem:<20} {len(x):>6} 根  "
                      f"{x['date'].min().date()} → {x['date'].max().date()}")
            except Exception:
                print(f"{indent}   {fp.stem:<20} (读取失败)")
        if len(fps) > 5:
            print(f"{indent}   ... 其余 {len(fps) - 5} 个")
        if show_symbols and fps:
            print(f"{indent}   标的清单 ({len(fps)}):")
            for line in chunk_list([f.stem for f in fps], 6, indent=indent + "     "):
                print(line)

    for sub in sorted(SANDBOX.iterdir()):
        if sub.is_dir():
            show_dir(sub)
            for sub2 in sorted(x for x in sub.iterdir() if x.is_dir()):
                show_dir(sub2, indent="        ", depth=1)
        else:
            print(f"\n   {sub.name}  {sub.stat().st_size / 1e6:.1f} MB")


def main():
    ap = argparse.ArgumentParser(description="数据资产全清单")
    ap.add_argument("--no-symbols", action="store_true", help="不列标的清单")
    args = ap.parse_args()
    show = not args.no_symbols

    print("=" * 100)
    print("凛冬堡 · 数据资产全清单")
    print("=" * 100)
    dbs = sorted(DATA.glob("*.db"))
    grand_rows = grand_syms = 0
    for p in dbs:
        r, s = probe_db(p, show)
        grand_rows += r
        grand_syms = max(grand_syms, s)
    probe_sandbox(show)

    print(f"\n{'=' * 100}")
    print(f"  汇总: 库 {len(dbs)} 个")
    total_sz = sum(p.stat().st_size for p in dbs) / 1e6
    print(f"  总行数 {grand_rows:,} 行 | 库总体积 {total_sz:.0f} MB | 单库最大标的数 {grand_syms}")
    print("=" * 100)
    return 0


if __name__ == "__main__":
    sys.exit(main())
