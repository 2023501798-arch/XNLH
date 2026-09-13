#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
空中花园 · 高频候选池筛查 (screen_symbols)
==========================================
对一批 xyz 权益标的批量取 3m K 线 (7 天), 逐个算四个量并排序, 回答:
**哪个标的的价差结构, 值得投入做单标的深挖?**

筛的是"值不值得深挖", 不是"能不能赚" —— 后者要 L2 数据才谈得上。

三个判据 (任一不达标即淘汰):
  A. 估计有效价差 (Corwin-Schultz 中位数) > 双边 maker 费 0.58 bp
     —— 做市/被动成交的结构性空间
  B. 每 bar σ > 双边 maker 费 —— 波动盖得住成本
  C. 朴素反转规则毛收益 > 0 且 |t| > 2 —— 至少有一条方向性线索

用法:
    python3 quant/research/hanging_garden/screen_symbols.py --top 12
    python3 quant/research/hanging_garden/screen_symbols.py --symbols MRNA,IREN,RIVN
"""
import argparse
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_QUANT = _HERE.parent.parent
for _p in (str(_QUANT), str(_QUANT.parent), str(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from hl.client import HyperliquidClient                        # noqa: E402
from hl.symbols import get_symbol_resolver                     # noqa: E402
import analyze_hf as A                                         # noqa: E402
from fetch_hf import SESSIONS, fetch_chunk, session_of         # noqa: E402

INTERVAL = "3m"
DAYS = 7
CHUNK_H = 48
FEE_MAKER_RT = A.FEE_MAKER_RT
FEE_TAKER_RT = A.FEE_TAKER_RT


def gather(client, coin: str, days: int) -> list:
    """拉 DAYS 天 INTERVAL K 线, 返回按 ts 排序的 (ts,o,h,l,c,v,n) 元组列表。"""
    now = int(time.time() * 1000)
    start = now - days * 86400 * 1000
    step = CHUNK_H * 3600 * 1000
    got, cur = {}, start
    while cur < now:
        end = min(cur + step, now)
        try:
            for r in fetch_chunk(client, coin, INTERVAL, cur, end):
                got[int(r["t"])] = (int(r["t"]), float(r["o"]), float(r["h"]),
                                    float(r["l"]), float(r["c"]), float(r["v"]),
                                    int(r.get("n") or 0))
        except Exception:                                       # noqa: BLE001
            pass
        cur = end
        time.sleep(0.15)
    return [got[k] for k in sorted(got)]


def screen(client, resolver, base: str) -> dict:
    out = {"symbol": base, "ok": False}
    try:
        if not resolver.has_symbol(base):
            out["err"] = "Resolver 未收录"
            return out
        coin = resolver.to_api_name(base)
        rows = gather(client, coin, DAYS)
        if len(rows) < 200:
            out["err"] = f"样本不足 ({len(rows)})"
            return out

        import math
        import statistics as st
        closes = [r[4] for r in rows]
        rets = [math.log(closes[i] / closes[i - 1]) * 10000.0
                for i in range(1, len(closes))
                if closes[i - 1] > 0 and closes[i] > 0]
        if len(rets) < 100:
            out["err"] = "有效收益不足"
            return out

        med, mean, _ = A.corwin_schultz(rows)
        g = [(-1.0 if rets[i] > 0 else 1.0) * rets[i + 1]
             for i in range(len(rets) - 1)]
        gross = st.mean(g)
        gsd = st.pstdev(g)
        t = gross / (gsd / math.sqrt(len(g))) if gsd else 0.0

        out.update(
            ok=True, coin=coin, session=session_of(base), bars=len(rows),
            sigma=st.pstdev(rets),
            spread_med=med * 10000, spread_mean=mean * 10000,
            rev_gross=gross, rev_t=t,
            rev_net_maker=gross - FEE_MAKER_RT,
            rev_net_taker=gross - FEE_TAKER_RT,
            trades_med=st.median([r[6] for r in rows]),
        )
        out["pass_spread"] = out["spread_med"] > FEE_MAKER_RT
        out["pass_vol"] = out["sigma"] > FEE_MAKER_RT
        out["pass_rev"] = gross > 0 and abs(t) > 2
        out["n_pass"] = sum([out["pass_spread"], out["pass_vol"], out["pass_rev"]])
        return out
    except Exception as e:                                      # noqa: BLE001
        out["err"] = f"{type(e).__name__}: {e}"
        return out


def main() -> int:
    ap = argparse.ArgumentParser(description="高频候选池筛查 (只读)")
    ap.add_argument("--top", type=int, default=12,
                    help="按当日名义成交额取前 N 只 (来自 _universe.json)")
    ap.add_argument("--symbols", type=str, default=None, help="逗号分隔, 覆盖 --top")
    args = ap.parse_args()

    import json
    uni = _HERE / "_universe.json"
    if args.symbols:
        syms = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    elif uni.exists():
        rows = json.loads(uni.read_text(encoding="utf-8"))
        rows = [r for r in rows if r["market"] in ("US", "KR") and r["volume"] > 0]
        syms = [r["base"] for r in rows[:args.top]]
    else:
        print("FATAL: 无 _universe.json 且未给 --symbols")
        return 1

    print("=" * 108)
    print(f"  空中花园 · 高频候选池筛查 — {INTERVAL} × {DAYS} 天 × {len(syms)} 只")
    print(f"  费率地板: 双边 maker {FEE_MAKER_RT:.2f} bp | 双边 taker {FEE_TAKER_RT:.2f} bp")
    print("=" * 108)

    resolver = get_symbol_resolver()
    client = HyperliquidClient(timeout_s=15.0, max_retries=3)
    res = []
    for i, s in enumerate(syms, 1):
        r = screen(client, resolver, s)
        res.append(r)
        if r["ok"]:
            print(f"  [{i:>2}/{len(syms)}] {s:<10} σ {r['sigma']:>6.2f}bp | "
                  f"价差中位 {r['spread_med']:>6.2f}bp | 反转毛 {r['rev_gross']:>7.3f}bp "
                  f"(t={r['rev_t']:>5.2f}) | 过 {r['n_pass']}/3")
        else:
            print(f"  [{i:>2}/{len(syms)}] {s:<10} ✗ {r.get('err')}")

    ok = [r for r in res if r["ok"]]
    ok.sort(key=lambda r: -r["spread_med"])
    print()
    print("─" * 108)
    print(f"  {'标的':<10}{'会话':<6}{'σ bp':>8}{'价差中位':>10}{'价差均值':>10}"
          f"{'反转毛':>9}{'t':>7}{'净(maker)':>11}{'过':>5}")
    print("─" * 108)
    for r in ok:
        print(f"  {r['symbol']:<10}{r['session']:<6}{r['sigma']:>8.2f}"
              f"{r['spread_med']:>10.2f}{r['spread_mean']:>10.2f}"
              f"{r['rev_gross']:>9.3f}{r['rev_t']:>7.2f}"
              f"{r['rev_net_maker']:>11.3f}{r['n_pass']:>5}/3")
    print("─" * 108)
    full = [r for r in ok if r["n_pass"] == 3]
    print(f"  三判据全过: {len(full)} 只" + (f" → {', '.join(r['symbol'] for r in full)}"
                                            if full else " (无)"))
    print("  判据: A 价差中位>0.58bp | B σ>0.58bp | C 反转毛>0 且 |t|>2")
    print("  ⚠️ 全部为 3m OHLCV 中价假设, 是上界不是可交易收益; 无 L2 数据, 未计逆向选择。")
    print()

    out = _HERE / "_screen.json"
    out.write_text(json.dumps(ok, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  已落盘: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
