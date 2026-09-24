#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 门槛×容量联合扫描 (thresh_scan)
==========================================
**动机**: `factor_five_gate` 显示 `ret_z_24` 在生产库上五关 4/5,
唯一缺口是随机对照的日Sharpe 显著性 (p=0.12); 障碍是**容量**
(需并发 9, 生产 `max_positions=5`)。

**本脚本找唯一不需要改架构的路径**: 提高信号门槛 (`rk_thresh`) ——
只取截面最极端的 10%/5% 标的, 减少笔数、提高每笔质量, 适配 5 仓位上限。

扫描: rk_thresh ∈ {0.80, 0.85, 0.90, 0.95} × max_symbols ∈ {1, 2, 3}

用法:
  python quant/research/lindongbao/tools/thresh_scan.py
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
_RESEARCH = _HERE.parents[1]
_QUANT_DIR = _RESEARCH.parent
for _p in [str(_QUANT_DIR), str(_RESEARCH), str(_HERE)]:
    if _p in sys.path:
        sys.path.remove(_p)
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

from factor_lab import find_available_db, load_universe_data   # noqa: E402
from regime_profiler import load_symbols, CRYPTO, COMMODITY, FX  # noqa: E402
from factor_five_gate import (                                  # noqa: E402
    build_panel, trades_from_panel, make_idx, summarize,
    register_variants, FEE_HL,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

THRESHES = [0.80, 0.85, 0.90, 0.95]
CAPS = [1, 2, 3]

# 池子污染物 (HL 上的加密/meme 永续) —— 用于回归探针断言
JUNK_PROBE = {"HEMI", "INIT", "MEGA", "FARTCOIN", "BOME", "HMSTR", "VVV", "BTW"}


def base_of(symbol):
    """去掉库内命名前缀/后缀 → 裸代码 (XYZ-AAPL → AAPL; AAPLUSDT → AAPL)"""
    return str(symbol).replace("XYZ-", "").replace("USDT", "")


def production_universe():
    """生产股票池白名单 = 选股域 `symbols.base_asset` 集合 (**现役真源**)

    这是**权威口径**（生产实际在评估/交易的股票永续名单）。

    [2026-09-21 真源切换] 旧源 `quant/data/universe_hl.db` 已随 Python 时代退役
    (登记见 `quant/data/README.md`「历史退役·勿复活」) → 白名单一直读不到,
    本函数恒返 None, 调用方静默回退黑名单, R09 探针因此长红。
    现役真源 = **`quant/universe/universe.db`** (周二轮换盖章的那份), 实测
    119 行全为 `XYZ-` 前缀 stock perp、零加密/meme; 现役 64 只池 100% ⊆ 该白名单
    → **本次切换不改变任何标的池, 只是让白名单重新可用** (零口径风险)。
    读不到时仍返回 None → 调用方回退黑名单 (并在 stderr 提示)。
    """
    for p in (_QUANT_DIR / "universe" / "universe.db",    # 现役: 选股域盖章库
              _QUANT_DIR / "data" / "universe_hl.db"):    # 兼容: 退役旧库 (若被恢复)
        if not p.exists():
            continue
        try:
            c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            try:
                out = {str(r[0]) for r in c.execute("SELECT base_asset FROM symbols")}
                if out:
                    return out
            finally:
                c.close()
        except Exception:                                    # noqa: BLE001
            continue
    return None


def list_symbols(db_file, min_bars):
    """统一标的池 —— 股票/ETF 白名单口径

    [R08 修正 2026-09-14] 旧版 `load_data_auto` 直接 `GROUP BY symbol` 把**全库**
    标的装了进来，含加密/meme 永续 (HEMI/INIT/MEGA/FARTCOIN/BOME…) → 少数垃圾标的
    支配了收益，并制造出"HL 现役为负""两库时段结构镜像"两个假结论。

    [R09 修正 2026-09-14] 仅靠黑名单不够: `alpha_os.db` 的 `CRYPTO` 名单只剔 ~14 个
    主流币，池内仍以山寨/meme 为主 (BTW/TUT/VELVET/AKE/BEAT…)。现改为:
      - HL 库 (`XYZ-` 前缀, 天然是股票永续): 前缀 + 商品/外汇剔除
      - 无前缀库 (alpha_os):  **生产股票池白名单**(95 只) ∩ 库内可用标的
    """
    conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if "ohlcv_1h" in tables:
            syms = load_symbols(conn, min_bars)
        elif "ohlcv" in tables:                    # 旧库 (毫秒 ts): 复刻黑名单口径
            raw = [r[0] for r in conn.execute(
                "SELECT symbol FROM ohlcv WHERE interval='1h' "
                "GROUP BY symbol HAVING COUNT(*) >= ?", (min_bars,))]
            excl = CRYPTO | COMMODITY | FX
            syms = [s for s in raw if base_of(s) not in excl]
        else:
            raise ValueError(f"未知库结构: {sorted(tables)}")
    finally:
        conn.close()

    # 白名单: 只对"无 XYZ- 前缀约定"的库生效 (HL 库由前缀保证)
    if syms and not syms[0].startswith("XYZ-"):
        wl = production_universe()
        if wl:
            syms = [s for s in syms if base_of(s) in wl]
        else:
            print("[WARN] 生产股票池白名单不可读 (universe/universe.db 与旧 universe_hl.db 均不可用), "
                  "本次回退黑名单口径", file=sys.stderr)
    return syms


def load_data_auto(db_file, min_bars):
    """自动适配两种库结构 + **统一标的池** (见 `list_symbols`)
      - ohlcv_1h  (alpha_os.db / hyperliquid_1h.db): ts 为 TEXT
      - ohlcv + interval 列 (stock_perp.db):         ts 为毫秒 int
    """
    conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    data = {}
    try:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if "ohlcv_1h" in tables:
            syms = list_symbols(db_file, min_bars)
            for s in syms:
                df = pd.read_sql(
                    "SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
                    "WHERE symbol=? ORDER BY ts", conn, params=[s])
                if df.empty:
                    continue
                df["ts"] = pd.to_datetime(df["ts"])
                df["symbol"] = s          # build_breakout_opening_signal 需要
                data[s] = df
        elif "ohlcv" in tables:
            syms = list_symbols(db_file, min_bars)     # 同一剔除口径
            for s in syms:
                df = pd.read_sql(
                    "SELECT ts, open, high, low, close, volume FROM ohlcv "
                    "WHERE symbol=? AND interval='1h' ORDER BY ts",
                    conn, params=[s])
                if df.empty:
                    continue
                df["ts"] = (pd.to_datetime(df["ts"], unit="ms", utc=True)
                            .dt.tz_localize(None))
                df["symbol"] = s          # build_breakout_opening_signal 需要
                data[s] = df
        else:
            raise ValueError(f"未知库结构: {sorted(tables)}")
    finally:
        conn.close()
    return data


def main():
    ap = argparse.ArgumentParser(description="门槛×容量联合扫描")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "alpha_os.db"))
    ap.add_argument("--hold", type=int, default=3)
    ap.add_argument("--min-bars", type=int, default=2000)
    args = ap.parse_args()

    register_variants()
    db_file = find_available_db(args.db)
    print("=" * 108)
    print("凛冬堡 · 门槛×容量联合扫描 — 能否在 5 仓位上限下兑现 ret_z_24?")
    print("=" * 108)
    print(f"  数据源: {Path(db_file).name} | 费用: HL 极限 {FEE_HL} bp/笔 | "
          f"持有 {args.hold} bar")

    data = load_data_auto(db_file, args.min_bars)
    idx = make_idx(data)
    print(f"  标的 {len(data)} 只\n")

    print(f"  {'门槛':>6} {'每bar':>6} {'笔数':>7} {'笔/天':>7} {'并发≈':>6} "
          f"{'每笔bp':>8} {'每笔Sharpe':>11} {'笔胜率':>7} {'日Sharpe':>9} "
          f"{'MDD':>8} {'累计':>8}")
    print("  " + "-" * 104)
    best = None
    p = build_panel("ret_z_24_var", data, args.hold)   # 只建一次 (循环内重复建会慢 12x)
    for th in THRESHES:
        for cap in CAPS:
            bt = trades_from_panel(p, data, idx, args.hold, cap, FEE_HL,
                                   rk_thresh=th)
            s = summarize(bt)
            if not s:
                continue
            n_days = max(bt["date"].nunique(), 1)
            per_day = s["n"] / n_days
            conc = per_day * args.hold / 8.0
            # 适配 5 仓位: 并发 <= 5 且 日Sharpe 越高越好
            tag = ""
            if conc <= 5.5 and (best is None or s["d_sharpe"] > best[3]):
                best = (th, cap, conc, s["d_sharpe"], s)
                tag = "  ⭐ 5仓位内最优"
            print(f"  {th:>6.2f} {cap:>6} {s['n']:>7} {per_day:>7.1f} {conc:>6.1f} "
                  f"{s['per_trade']:>+8.2f} {s['pt_sharpe']:>11.4f} {s['win']:>6.1%} "
                  f"{s['d_sharpe']:>9.2f} {s['mdd']:>7.1%} {s['cum']:>+7.1%}{tag}")

    print("\n" + "=" * 108)
    print("判读")
    print("=" * 108)
    if best:
        th, cap, conc, ds, s = best
        print(f"  5 仓位上限内最优: 门槛 rk>={th:.2f} × 每bar {cap} 笔")
        print(f"    并发≈{conc:.1f} | 笔数 {s['n']} | 每笔 {s['per_trade']:+.2f} bp | "
              f"笔胜率 {s['win']:.1%}")
        print(f"    日Sharpe {ds:.2f} | MDD {s['mdd']:.1%} | 累计 {s['cum']:+.1%}")
        print(f"\n  参考: 现役 (HL费率) 日Sharpe 1.39 | MDD −3.6% | 累计 +6.0%")
        verdict = "✅ 优于现役, 值得走完整五关" if ds > 1.39 else "❌ 未优于现役"
        print(f"  → {verdict}")
    else:
        print("  ❌ 无配置能在 5 仓位内产生有效样本")
    return 0


if __name__ == "__main__":
    sys.exit(main())
