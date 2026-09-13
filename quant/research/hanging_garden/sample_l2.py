#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
空中花园 · L2 盘口采样器 (sample_l2)
=====================================
按固定节拍抓取 xyz 权益类全标的的 L2 盘口快照, 追加进本沙盒 SQLite,
**长期积累真实价差/深度/失衡时间序列**。

为什么需要它 (FINDINGS §3):
    纯 OHLCV 反推价差已被证伪 (Corwin-Schultz 在高波动下失真)。真实价差必须
    直接测。HL 公共 API 只给**当前**盘口, 没有历史 → 只能自己按节拍采。
    这是零成本、无凭据依赖的路径 (对比 Reservoir 需 AWS 凭据)。

采样什么 (每个标的每行):
    mid / spread_bps / 前N档买卖深度 / 档位失衡 / 盘口档数

网络铁律: 复用 `quant.hl.client.HyperliquidClient.get_l2_book`, 严禁手搓 HTTP。
落库只写本沙盒 `_l2.db`, 不碰任何生产路径。

用法:
    # 全 xyz 权益池采样一次
    python3 quant/research/hanging_garden/sample_l2.py

    # 指定标的 / 指定档位
    python3 quant/research/hanging_garden/sample_l2.py --symbols ARM,SKHX --levels 10

    # 只打印不落库
    python3 quant/research/hanging_garden/sample_l2.py --dry-run
"""
import argparse
import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_QUANT = _HERE.parent.parent
for _p in (str(_QUANT), str(_QUANT.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from hl.client import HyperliquidClient                      # noqa: E402
from hl.symbols import get_symbol_resolver                   # noqa: E402

DEFAULT_DB = _HERE / "_l2.db"
UNIVERSE = _HERE / "_universe.json"
REQUEST_GAP_S = 0.15          # 标的间间隔, 与项目 audit_hl_liquidity.py 同口径

SESSIONS = {"US": (13, 20), "KR": (0, 7), "24_7": (0, 24)}

DDL = """
CREATE TABLE IF NOT EXISTS l2_snapshots (
    ts_utc      TEXT NOT NULL,
    ts_ms       INTEGER NOT NULL,
    symbol      TEXT NOT NULL,
    session     TEXT,
    mid         REAL,
    spread_bps  REAL,
    bid_depth_usd REAL,
    ask_depth_usd REAL,
    imbalance   REAL,
    n_bid       INTEGER,
    n_ask       INTEGER,
    PRIMARY KEY (ts_ms, symbol)
);
CREATE INDEX IF NOT EXISTS idx_l2_sym_ts ON l2_snapshots(symbol, ts_ms);
"""


def session_of(base: str) -> str:
    try:
        from trading.signal_builder import classify_session
        s = classify_session(base)
        return s if s in SESSIONS else "US"
    except Exception:                                       # noqa: BLE001
        return "US"


def in_session(sess: str, hour_utc: int) -> bool:
    lo, hi = SESSIONS.get(sess, (0, 24))
    return lo <= hour_utc < hi


def default_symbols() -> list:
    """默认标的池: _universe.json 里 US/KR 且有成交额的。"""
    if not UNIVERSE.exists():
        return []
    rows = json.loads(UNIVERSE.read_text(encoding="utf-8"))
    return [r["base"] for r in rows
            if r["market"] in ("US", "KR") and (r["volume"] or 0) > 0]


def main() -> int:
    ap = argparse.ArgumentParser(description="L2 盘口采样 (只读 API, 落沙盒库)")
    ap.add_argument("--symbols", type=str, default=None, help="逗号分隔, 覆盖默认池")
    ap.add_argument("--levels", type=int, default=5, help="深度统计档位数 (默认 5)")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--dry-run", action="store_true", help="只打印不落库")
    ap.add_argument("--only-in-session", action="store_true",
                    help="只采当前处于该标的会话窗内的标的")
    args = ap.parse_args()

    syms = ([s.strip().upper() for s in args.symbols.split(",") if s.strip()]
            if args.symbols else default_symbols())
    if not syms:
        print("FATAL: 无标的可采 (缺 _universe.json 且未给 --symbols)")
        return 1

    now = datetime.now(timezone.utc)
    now_ms = int(now.timestamp() * 1000)
    ts_utc = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    hour = now.hour

    if args.only_in_session:
        syms = [s for s in syms if in_session(session_of(s), hour)]
        if not syms:
            print(f"  {ts_utc} — 当前 UTC {hour:02d} 时, 无标的处于会话窗内, 跳过")
            return 0

    resolver = get_symbol_resolver()
    client = HyperliquidClient(timeout_s=10.0, max_retries=3)

    print("=" * 96)
    print(f"  空中花园 · L2 盘口采样 | {ts_utc} | UTC {hour:02d} 时 | "
          f"{len(syms)} 只 | {args.levels} 档")
    print("=" * 96)

    rows, n_err = [], 0
    for i, s in enumerate(syms, 1):
        sess = session_of(s)
        try:
            if not resolver.has_symbol(s):
                continue
            book = client.get_l2_book(resolver.to_api_name(s),
                                      depth_levels=max(args.levels, 5) + 5)
            bb, ba = book.get("best_bid"), book.get("best_ask")
            sp = book.get("spread_pct")
            if not bb or not ba or sp is None:
                n_err += 1
                continue
            bids, asks = book.get("bids") or [], book.get("asks") or []
            bd = sum(px * sz for px, sz in bids[:args.levels])
            ad = sum(px * sz for px, sz in asks[:args.levels])
            tot = bd + ad
            rows.append((ts_utc, now_ms, s, sess, (bb + ba) / 2.0, sp * 100.0,
                         bd, ad, ((bd - ad) / tot if tot else 0.0),
                         len(bids), len(asks)))
            print(f"  [{i:>3}/{len(syms)}] {s:<10}{sess:<6}"
                  f"价差 {sp*100.0:>7.2f}bp  买深 ${bd:>10,.0f}  卖深 ${ad:>10,.0f}")
        except Exception as e:                              # noqa: BLE001
            n_err += 1
            if i <= 3 or n_err <= 3:
                print(f"  [{i:>3}/{len(syms)}] {s:<10} ✗ {type(e).__name__}: {e}")
        time.sleep(REQUEST_GAP_S)

    print("-" * 96)
    print(f"  成功 {len(rows)} 只 | 失败/跳过 {n_err + (len(syms) - len(rows) - n_err)} 只")

    if not rows:
        print("  无有效样本, 未落库")
        return 1

    in_sess = sum(1 for r in rows if in_session(r[3], hour))
    print(f"  其中处于各自会话窗内: {in_sess} 只 "
          f"({'盘中有参考价值' if in_sess else '⚠️ 全部在会话外, 价差偏宽, 仅供基线'})")

    if args.dry_run:
        print("  --dry-run: 未落库")
        return 0

    db = Path(args.db)
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db))
    try:
        con.executescript(DDL)
        con.executemany(
            "INSERT OR REPLACE INTO l2_snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        con.commit()
        tot = con.execute("SELECT COUNT(*), COUNT(DISTINCT ts_ms) FROM l2_snapshots").fetchone()
    finally:
        con.close()

    print(f"  落库 {db} — 累计 {tot[0]:,} 行 / {tot[1]:,} 个采样时点")
    return 0


if __name__ == "__main__":
    sys.exit(main())
