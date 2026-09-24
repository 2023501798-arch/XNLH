#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""临时: 实盘账本体检 (trading_log.db) —— 现役到底跑得怎么样"""
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 账本以 config.paths 单一事实源为准 (旧路径 quant/data/trading_log.db 已随数据迁移失效)
_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(_ROOT))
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
try:
    from config.paths import get_db_path as _get_db_path
    DB = Path(_get_db_path('trading_log.db'))
except Exception:  # noqa: BLE001
    DB = _ROOT / 'data' / 'trading_log.db'
con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)

print("=" * 88)
print("实盘账本体检 (trading_log.db)")
print("=" * 88)
for t in ("equity", "trades", "orders", "daily_reports"):
    try:
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({t})")]
        n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"  {t:<16} {n:>6} 行  cols={cols}")
    except Exception as e:
        print(f"  {t:<16} {type(e).__name__}")

# --- equity 原始确认 ---
try:
    print("\n【equity 原始】")
    for r in con.execute("SELECT ts, equity, capital, positions FROM equity "
                         "ORDER BY ts DESC LIMIT 4"):
        print("   ", r)
    print("    最早 2 条:")
    for r in con.execute("SELECT ts, equity, capital, positions FROM equity "
                         "ORDER BY ts ASC LIMIT 2"):
        print("   ", r)
    for r in con.execute("SELECT substr(ts,1,10) d, COUNT(*), MAX(equity) "
                         "FROM equity GROUP BY d ORDER BY d DESC LIMIT 12"):
        print(f"    {r[0]}  {r[1]:>5} 条  max equity {r[2]}")
except Exception as ex:
    print(f"  equity 原始读失败: {ex}")

# --- equity 曲线 ---
try:
    e = pd.read_sql("SELECT * FROM equity", con)
    tscol = next(c for c in e.columns if "t" in c.lower() or "date" in c.lower())
    vcol = next(c for c in e.columns
                if any(k in c.lower() for k in ("nav", "equity", "total", "value")))
    e[tscol] = pd.to_datetime(e[tscol])
    e = e.sort_values(tscol)
    s = e.set_index(tscol)[vcol].astype(float)
    # 日末
    d = s.resample("1D").last().dropna()
    if len(d) > 2:
        r = d.pct_change().dropna()
        eq = d / d.iloc[0]
        mdd = (eq / eq.cummax() - 1).min()
        print(f"\n【净值】{d.index[0].date()} → {d.index[-1].date()} "
              f"({len(d)} 天, 快照 {len(s)} 条)")
        print(f"  期初 {d.iloc[0]:,.2f} → 期末 {d.iloc[-1]:,.2f}  "
              f"= {(d.iloc[-1] / d.iloc[0] - 1) * 100:+.2f}%")
        print(f"  日波动 {r.std() * 100:.2f}% | Sharpe {r.mean() / (r.std() + 1e-12) * np.sqrt(365):.2f}"
              f" | MDD {mdd * 100:.2f}%")
        print(f"  最好日 {r.max() * 100:+.2f}% | 最差日 {r.min() * 100:+.2f}%")
except Exception as ex:
    print(f"\n【净值】解析失败: {type(ex).__name__}: {ex}")

# --- trades 明细 ---
try:
    tr = pd.read_sql("SELECT ts, symbol, direction, pnl, pnl_pct, exit_type, "
                     "fee_total, funding_paid FROM trades ORDER BY ts", con)
    tr["ts"] = pd.to_datetime(tr["ts"], errors="coerce")
    print(f"\n【成交】{len(tr)} 笔 | 跨度 {tr['ts'].min()} → {tr['ts'].max()}")
    for c in ("pnl", "pnl_pct", "fee_total", "funding_paid"):
        tr[c] = pd.to_numeric(tr[c], errors="coerce")
    print(f"  pnl_pct : 均值 {tr['pnl_pct'].mean():+.3f}% | 中位 {tr['pnl_pct'].median():+.3f}%"
          f" | 胜率 {(tr['pnl_pct'] > 0).mean():.1%} | 合计 {tr['pnl_pct'].sum():+.1f}%")
    print(f"  pnl     : 合计 {tr['pnl'].sum():+.2f} (账户规模未知, 看比值)")
    print(f"  费用    : fee_total 合计 {tr['fee_total'].sum():+.2f} | "
          f"funding_paid 合计 {tr['funding_paid'].sum():+.2f}")
    print(f"  出场类型: {tr['exit_type'].value_counts().to_dict()}")
    print(f"  按 symbol: 前 6 = "
          f"{tr.groupby('symbol').pnl_pct.mean().sort_values().head(3).to_dict()} "
          f"... {tr.groupby('symbol').pnl_pct.mean().sort_values().tail(3).to_dict()}")
    print("\n  按月 (pnl_pct 合计 / 笔数):")
    g = tr.groupby(tr["ts"].dt.to_period("M"))["pnl_pct"].agg(["sum", "count", "mean"])
    print(g.to_string())
except Exception as ex:
    print(f"\n【成交】解析失败: {type(ex).__name__}: {ex}")
con.close()
