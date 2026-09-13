#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
空中花园 · 高频数据取数 (fetch_hf)
===================================
从 Hyperliquid 公共 Info API 的 `candleSnapshot` 拉单标的多日 K 线, 落进本沙盒
本地 SQLite。**不碰任何生产路径。**

为什么不用 Reservoir:
    Reservoir 有 1 秒 K 线与 20 档盘口, 但交付走 AWS S3 requester pays,
    本地无 AWS 凭据 (见 README §五)。本工具走 HL 公共 API, 零凭据零成本,
    能拿到的**最细粒度是 1 分钟**(HL candleSnapshot 支持 1m 起)。

网络铁律: 复用 `quant.hl.client.HyperliquidClient._post_info`, 严禁手搓 HTTP。
本工具是**一次性取数**, 取完落库; 后续回测/分析只读本地库, 计算过程零网络 I/O
(README §二 第 6 条)。

用法:
    # 单标的 7 天 1m
    python3 quant/research/hanging_garden/fetch_hf.py --symbol SNDK --days 7

    # 换粒度 / 换标的
    python3 quant/research/hanging_garden/fetch_hf.py --symbol SAMSUNG --interval 1m --days 14

    # 只体检不落库
    python3 quant/research/hanging_garden/fetch_hf.py --symbol SNDK --days 7 --dry-run
"""
import argparse
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_QUANT = _HERE.parent.parent
_PROJECT = _QUANT.parent

for _p in (str(_QUANT), str(_PROJECT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from hl.client import HyperliquidClient                      # noqa: E402
from hl.symbols import get_symbol_resolver                   # noqa: E402

DEFAULT_DB = _HERE / "_hf.db"

# 单次请求窗口。HL candleSnapshot 单次返回有条数上限, 按 2 天切最稳
# (1m × 2 天 = 2880 条, 远低于上限)。
CHUNK_HOURS = 48

# 会话窗 (UTC), 与生产 signal_builder 口径一致, 用于覆盖率判读
SESSIONS = {
    "US": (13, 20),      # UTC 13:00-20:00
    "KR": (0, 7),        # UTC 00:00-06:30
    "24_7": (0, 24),
}

DDL = """
CREATE TABLE IF NOT EXISTS candles (
    symbol   TEXT NOT NULL,
    interval TEXT NOT NULL,
    ts_ms    INTEGER NOT NULL,
    open     REAL, high REAL, low REAL, close REAL,
    volume   REAL, trades INTEGER,
    PRIMARY KEY (symbol, interval, ts_ms)
);
CREATE INDEX IF NOT EXISTS idx_candles_sym_ts ON candles(symbol, interval, ts_ms);
"""


def ms_to_utc(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M")


def session_of(base: str) -> str:
    """判定会话归属。复用生产 classify_session; 失败退回 US。"""
    try:
        from trading.signal_builder import classify_session
        s = classify_session(base)
        return s if s in SESSIONS else "US"
    except Exception:                                       # noqa: BLE001
        return "US"


def fetch_chunk(client, coin: str, interval: str, start_ms: int, end_ms: int) -> list:
    """拉一个时间窗的 K 线。返回原始 dict 列表。"""
    return client._post_info({
        "type": "candleSnapshot",
        "req": {"coin": coin, "interval": interval,
                "startTime": start_ms, "endTime": end_ms},
    }) or []


def main() -> int:
    ap = argparse.ArgumentParser(description="HL 高频 K 线取数 (只读, 落本地沙盒库)")
    ap.add_argument("--symbol", required=True, help="内部标的代码, 如 SNDK / SAMSUNG")
    ap.add_argument("--interval", default="1m",
                    help="K 线粒度 (HL 支持 1m/3m/5m/15m/30m/1h/... 默认 1m)")
    ap.add_argument("--days", type=int, default=7, help="回溯天数 (默认 7)")
    ap.add_argument("--db", default=str(DEFAULT_DB), help=f"本地库 (默认 {DEFAULT_DB})")
    ap.add_argument("--dry-run", action="store_true", help="只体检, 不落库")
    args = ap.parse_args()

    base = args.symbol.upper()
    resolver = get_symbol_resolver()
    if not resolver.has_symbol(base):
        print(f"FATAL: SymbolResolver 未收录 {base} (hl_meta.json 里没有)")
        return 1
    coin = resolver.to_api_name(base)
    sess = session_of(base)
    lo_h, hi_h = SESSIONS[sess]

    now_ms = int(time.time() * 1000)
    start_ms = now_ms - args.days * 86400 * 1000

    print("=" * 84)
    print("  空中花园 · 高频数据取数")
    print(f"  标的 {base} -> {coin} | 粒度 {args.interval} | 回溯 {args.days} 天")
    print(f"  会话归属 {sess} (UTC {lo_h:02d}:00-{hi_h:02d}:00) | 本地库 {args.db}")
    print(f"  窗口 {ms_to_utc(start_ms)} → {ms_to_utc(now_ms)} UTC")
    print("=" * 84)

    client = HyperliquidClient(timeout_s=15.0, max_retries=4)

    rows, cursor, n_chunks = [], start_ms, 0
    step = CHUNK_HOURS * 3600 * 1000
    while cursor < now_ms:
        end = min(cursor + step, now_ms)
        n_chunks += 1
        try:
            got = fetch_chunk(client, coin, args.interval, cursor, end)
        except Exception as e:                              # noqa: BLE001
            print(f"  [chunk {n_chunks}] {ms_to_utc(cursor)} 拉取失败: "
                  f"{type(e).__name__}: {e} — 跳过该窗")
            cursor = end
            time.sleep(0.3)
            continue
        rows.extend(got)
        print(f"  [chunk {n_chunks}] {ms_to_utc(cursor)} → {ms_to_utc(end)} "
              f"返回 {len(got):>5} 条")
        cursor = end
        time.sleep(0.2)                                     # 温和限频

    if not rows:
        print("FATAL: 一条都没拉到")
        return 1

    # 去重 (chunk 边界可能重叠) 并排序
    uniq = {int(r["t"]): r for r in rows}
    rows = [uniq[k] for k in sorted(uniq)]

    print()
    print(f"  去重后 {len(rows):,} 条 | "
          f"{ms_to_utc(rows[0]['t'])} → {ms_to_utc(rows[-1]['t'])} UTC")

    # 逐日体检: 实际 bar 数 vs 会话内理论 bar 数
    per_min = {"1m": 1, "3m": 3, "5m": 5, "15m": 15, "30m": 30, "1h": 60}.get(
        args.interval, 1)
    by_day = {}
    for r in rows:
        d = ms_to_utc(r["t"])[:10]
        h = datetime.fromtimestamp(r["t"] / 1000, timezone.utc).hour
        in_sess = (lo_h <= h < hi_h) if sess != "24_7" else True
        e = by_day.setdefault(d, {"all": 0, "sess": 0, "trades": 0, "vol": 0.0})
        e["all"] += 1
        if in_sess:
            e["sess"] += 1
        e["trades"] += int(r.get("n") or 0)
        e["vol"] += float(r.get("v") or 0)

    span_min = (hi_h - lo_h) * 60 if sess != "24_7" else 24 * 60
    theo = span_min // per_min
    print()
    print(f"  {'日期(UTC)':<12}{'总bar':>7}{'会话内bar':>10}{'理论':>7}{'覆盖':>8}"
          f"{'成交笔数':>10}{'成交量':>12}")
    print("  " + "-" * 68)
    for d in sorted(by_day):
        e = by_day[d]
        cov = e["sess"] / theo * 100 if theo else 0
        print(f"  {d:<12}{e['all']:>7,}{e['sess']:>10,}{theo:>7,}"
              f"{cov:>7.1f}%{e['trades']:>10,}{e['vol']:>12,.1f}")
    print("  " + "-" * 68)
    print("  注: 会话外无成交时不产 bar 属正常; 会话内覆盖 <90% 需查数据洞。")

    if args.dry_run:
        print("\n  --dry-run: 未落库")
        return 0

    db = Path(args.db)
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db))
    try:
        con.executescript(DDL)
        con.executemany(
            "INSERT OR REPLACE INTO candles "
            "(symbol, interval, ts_ms, open, high, low, close, volume, trades) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            [(base, args.interval, int(r["t"]), float(r["o"]), float(r["h"]),
              float(r["l"]), float(r["c"]), float(r["v"]), int(r.get("n") or 0))
             for r in rows])
        con.commit()
        total = con.execute("SELECT COUNT(*) FROM candles WHERE symbol=? AND interval=?",
                            (base, args.interval)).fetchone()[0]
    finally:
        con.close()

    print(f"\n  落库完成: {db}")
    print(f"  该标的累计 {total:,} 条 ({args.interval})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
