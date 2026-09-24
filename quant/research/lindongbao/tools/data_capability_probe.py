#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 数据能力盘点 (data_capability_probe)
==============================================
**开任何新课题之前先跑这个** —— 它回答"这个方向到底有没有数据"。

只读盘点 `quant/data/` 下各库的 schema / 行数 / 跨度，并高亮
**资金费(funding) / 持仓量(OI)** 相关字段是否存在。

2026-09-14 的结论（决定方向排序）：
  - ❌ **全库无资金费率数据** —— `broker.py` 只有实时查账户结算的接口，
       carry 方向**必须先建采集管道**才能开题
  - ❌ **无 OI 数据** —— 同上
  - ⚠️ `crypto_perp.db` **是空库**（0 行）—— `fetch_crypto_perp.py` 管道存在但从未填数
  - ✅ `hyperliquid_1h.db` 有 **265 标的** 1H bars（含 ~163 crypto/meme，
       正是 R08 为"现役股票分析"剔掉的那批）→ **独立 crypto 战线数据现成**
  - ✅ `alpha_os.db` 有 `ohlcv_1d` / `ohlcv_us_1d` → 低换手（日线）战线可用

用法:
  python quant/research/lindongbao/tools/data_capability_probe.py
"""
import sqlite3
import sys
from pathlib import Path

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

# ⚠️ 2026-09-14 分库后: binance_tradifi.db(新建, 币安历史) ; crypto_perp.db/universe.db 已删
DBS = ["binance_tradifi.db", "hyperliquid_1h.db", "alpha_os.db", "stock_perp.db"]
KEYS = ("fund", "interest", "open_interest", "oi_")


def main():
    print("=" * 78)
    print("凛冬堡 · 数据能力盘点")
    print("=" * 78)
    data = _QUANT / "data"
    for db in DBS:
        p = data / db
        if not p.exists():
            print(f"\n[{db}] ✗ 不存在")
            continue
        print(f"\n[{db}]  {p.stat().st_size / 1e6:.0f} MB")
        try:
            con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        except Exception as e:
            print(f"  打不开: {e}")
            continue
        hits = []
        empty = []
        for (t,) in con.execute("SELECT name FROM sqlite_master "
                                "WHERE type='table' ORDER BY name"):
            try:
                n = con.execute(f"SELECT COUNT(*) FROM '{t}'").fetchone()[0]
            except Exception:
                n = "?"
            cols = [r[1] for r in con.execute(f"PRAGMA table_info('{t}')")]
            mark = ""
            if any(k in c.lower() for c in cols for k in KEYS):
                mark = "  ← ⭐含资金费/OI"
                hits.append(t)
            if n == 0:
                empty.append(t)
            print(f"  {t:<24} rows={str(n):<12} cols={cols[:10]}{mark}")
        if hits:
            print(f"  ⭐ 命中关注字段: {hits}")
        else:
            print("  ⚠️ 无资金费 / OI 字段")
        if empty:
            print(f"  ⚠️ 空表: {empty}")
        con.close()
    print("\n" + "=" * 78)
    print("提示: 开新课题前, 先确认目标方向的数据列在上表里")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    sys.exit(main())
