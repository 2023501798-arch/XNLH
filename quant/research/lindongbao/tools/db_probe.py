#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 数据源探测 (db_probe)
================================
选库前必看: 各库的时间跨度、标的数、行数、ts 格式。
样本量决定了研究能得出多强的结论 —— 本工具就是为了避免"在 149 天上过拟合"。

用法: python quant/research/lindongbao/db_probe.py
"""
import sqlite3
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_QUANT = _HERE.parent.parent

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DBS = [
    ("alpha_os.db", "ohlcv_1h", "生产库 (全市场 206+ 标的)"),
    ("stock_perp.db", "ohlcv", "选股离线库 (144 股票/韩股, 长周期)"),
    ("hyperliquid_1h.db", "ohlcv_1h", "HL 投研库 (102+ 标的)"),
    ("crypto_perp.db", "ohlcv", "加密永续"),
]

print("=" * 96)
print("数据源探测")
print("=" * 96)
for name, table, note in DBS:
    p = _QUANT / "data" / name
    if not p.exists():
        print(f"  {name:<20} ✗ 文件缺失")
        continue
    try:
        c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        n, lo, hi = c.execute(
            f"SELECT COUNT(*), MIN(ts), MAX(ts) FROM {table}").fetchone()
        ns = c.execute(
            f"SELECT COUNT(DISTINCT symbol) FROM {table}").fetchone()[0]
        size_mb = p.stat().st_size / 1e6
        print(f"  {name:<20} 表 {table:<9} 行 {n:>10,} | 标的 {ns:>4} | "
              f"{size_mb:>7.1f}MB")
        print(f"    {'':<18} 跨度 {lo} → {hi}")
        print(f"    {'':<18} {note}")
        c.close()
    except Exception as e:
        print(f"  {name:<20} ✗ {type(e).__name__}: {e}")
print()
