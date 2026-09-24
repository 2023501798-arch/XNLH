#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · HL 盘口深度 → 美元容量 (hl_depth_capacity)
====================================================
**回答**：现役这套东西**能装多少钱**？（"做大了以后怎么配"的前置问题）

逻辑链：
    现役毛 +5.66bp/笔, 净 +3.0bp  (费率 1.15 + 价差 1.5 = 2.65bp)
    → 滑点预算: 再吃 1.5bp → 净利腰斩; 再吃 3bp → 归零
    → **单笔金额上限** = 冲击达 1.5bp 时的下单金额
    → **账户金额上限** = 单笔上限 × (槽位数 5) ÷ (2x 杠杆 → 每槽名义 = 0.4 × 本金)
                       = 2.5 × 单笔上限

方法：直连 HL 公共 Info API (quant/hl/client.get_l2_book) 取 L2 盘口,
      **逐档吃单**模拟不同金额市价单 → "金额 → 冲击(bp)"曲线。

安全：纯只读。**不写任何生产文件**（不碰 hl_liquid_whitelist.json）。

用法:
  python quant/research/lindongbao/studies/hl_depth_capacity.py
  python quant/research/lindongbao/studies/hl_depth_capacity.py --symbols SMSN,SNDK,KORU,ORCL,USAR
  python quant/research/lindongbao/studies/hl_depth_capacity.py --pool-from-db --extra NVDA,AAPL
"""
import argparse
import sqlite3
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_PROJECT_DIR = _HERE.parents[3]          # d:/XNLH (import quant.* 需要项目根)
_QUANT_DIR = _HERE.parents[2]            # d:/XNLH/quant
for _p in (str(_PROJECT_DIR), str(_QUANT_DIR), str(_HERE)):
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

UNIVERSE_DB = _QUANT_DIR / "universe" / "universe.db"

SIZES = [1_000, 2_500, 5_000, 10_000, 25_000, 50_000,
         100_000, 250_000, 500_000, 1_000_000]


def impact_bps(levels, usd, side="ask"):
    """逐档吃单: 返回 (有效冲击 bp, 是否吃穿整本)。levels = [(px, sz), ...]"""
    if not levels:
        return None, True
    best = levels[0][0]
    remain, cost, filled = usd, 0.0, 0.0
    for px, sz in levels:
        lvl_notional = px * sz
        take = min(remain, lvl_notional)
        if take <= 0:
            break
        cost += take
        filled += take / px          # 成交数量(币/股)
        remain -= take
        if remain <= 1e-9:
            break
    if filled <= 0:
        return None, True
    avg = cost / filled
    slip = (avg - best) / best * 1e4 if side == "ask" else (best - avg) / best * 1e4
    return float(slip), remain > 1e-6


def size_at(curve, target_bp):
    """曲线 [(usd, slip_bp, 吃穿?)] → 首次达到 target 的金额（线性插值）"""
    prev = None
    for usd, slip, ate_thru in curve:
        if slip is None:
            continue
        if slip >= target_bp:
            if prev is None:
                return usd
            u0, s0 = prev
            if slip == s0:
                return usd
            return u0 + (target_bp - s0) * (usd - u0) / (slip - s0)
        prev = (usd, slip)
    return None


def load_all_trading(db):
    """universe.db.symbols 里全部 TRADING 标的 (基础名)"""
    if not db.exists():
        return []
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT symbol FROM symbols WHERE status='TRADING' OR status IS NULL").fetchall()
    except Exception:
        rows = con.execute("SELECT symbol FROM symbols").fetchall()
    con.close()
    out = []
    for (s,) in rows:
        b = str(s).split("-", 1)[-1]
        if b not in out:
            out.append(b)
    return out


def load_pool(db):
    if not db.exists():
        return []
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    last = con.execute("SELECT MAX(eval_date) FROM asset_scores").fetchone()[0]
    rows = con.execute(
        "SELECT symbol FROM asset_scores WHERE eval_date=? AND final_score IS NOT NULL "
        "ORDER BY final_score DESC LIMIT 5", (last,)).fetchall()
    con.close()
    return [str(r[0]).split("-", 1)[-1] for r in rows]


def main():
    ap = argparse.ArgumentParser(description="HL 盘口深度 → 美元容量")
    ap.add_argument("--symbols", default="", help="逗号分隔 (内部名/基础名)")
    ap.add_argument("--pool-from-db", action="store_true",
                    help="从 universe.db 最新一期 Top5 取池")
    ap.add_argument("--all-from-db", action="store_true",
                    help="⭐ 扫全宇宙 (universe.db TRADING 全部) → 容量分布")
    ap.add_argument("--extra", default="NVDA,AAPL,TSLA,MSFT,SP500",
                    help="额外参照标的")
    ap.add_argument("--levels", type=int, default=20, help="L2 档位数")
    ap.add_argument("--slip-budget", type=float, default=1.5,
                    help="单笔滑点预算 bp (1.5=净利腰斩 / 3.0=归零)")
    ap.add_argument("--slots", type=int, default=5, help="并发槽位 (生产 max_positions)")
    ap.add_argument("--lev", type=float, default=2.0, help="杠杆倍数")
    ap.add_argument("--gap", type=float, default=0.35, help="请求间隔(秒)")
    ap.add_argument("--out", default="", help="把结果落盘为 JSON (供容量×alpha 交叉分析)")
    args = ap.parse_args()

    if args.symbols:
        syms = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    elif args.all_from_db:
        syms = load_all_trading(UNIVERSE_DB)
        print(f"全宇宙 (universe.db TRADING): {len(syms)} 个")
    elif args.pool_from_db:
        syms = load_pool(UNIVERSE_DB)
        print(f"生产池 (universe.db 最新一期 Top5): {syms}")
    else:
        syms = []
    for e in args.extra.split(","):
        e = e.strip().upper()
        if e and e not in syms:
            syms.append(e)
    if not syms:
        print("没有标的可测 (用 --symbols 或 --pool-from-db)")
        return 1

    from quant.hl.client import HyperliquidClient
    from quant.hl.symbols import get_symbol_resolver

    resolver = get_symbol_resolver()
    client = HyperliquidClient(timeout_s=10.0, max_retries=3)

    print("=" * 104)
    print("凛冬堡 · HL 盘口深度 → 美元容量 (纯只读, 不写任何生产文件)")
    print("=" * 104)
    print(f"  单笔滑点预算 {args.slip_budget}bp | 槽位 {args.slots} | 杠杆 {args.lev}x "
          f"→ 账户上限 = {args.slots / args.lev:.1f} × 单笔上限")
    print(f"  标的 {len(syms)} 个 | L2 档位 {args.levels}\n")

    rows = []
    for i, s in enumerate(syms, 1):
        try:
            coin = resolver.to_api_name(s)
            bk = client.get_l2_book(coin, depth_levels=args.levels)
        except Exception as e:
            print(f"  [{i:>2}/{len(syms)}] {s:<10} ERR {type(e).__name__}: {str(e)[:50]}")
            continue
        asks, bids = bk.get("asks") or [], bk.get("bids") or []
        if not asks or not bids:
            print(f"  [{i:>2}/{len(syms)}] {s:<10} 盘口为空")
            continue
        curve = []
        for usd in SIZES:
            sl, thru = impact_bps(asks, usd)
            curve.append((usd, sl, thru))
        s15 = size_at(curve, args.slip_budget)
        s30 = size_at(curve, 3.0)
        s50 = size_at(curve, 5.0)
        dep5 = sum(px * sz for px, sz in asks[:5])
        dep_bid5 = sum(px * sz for px, sz in bids[:5])
        spr = bk.get("spread_pct")
        rows.append(dict(sym=s, coin=coin,
                         spread_bps=(spr or 0) * 100,
                         dep5=dep5, dep_bid5=dep_bid5,
                         s15=s15, s30=s30, s50=s50, curve=curve))
        def fmt(x):
            return f"${x:,.0f}" if x else ">1M"
        if (not args.all_from_db) or i % 15 == 0 or i == len(syms):
            print(f"  [{i:>3}/{len(syms)}] {s:<10} 价差 {(spr or 0) * 100:>5.1f}bp | "
                  f"深度5档 买${dep_bid5:>9,.0f} 卖${dep5:>9,.0f} | "
                  f"滑点 {args.slip_budget}bp @ {fmt(s15):>7} | 3bp @ {fmt(s30):>7}")
        time.sleep(args.gap)

    if not rows:
        print("\n无有效盘口数据")
        return 1

    if args.out:
        import json
        from datetime import datetime, timezone
        outp = Path(args.out)
        if not outp.is_absolute():
            outp = _HERE / outp
        outp.parent.mkdir(parents=True, exist_ok=True)
        snap = {
            "snapshot_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "note": ("L2 快照 (瞬时)。深度随时段剧烈变化 —— 采集时刻决定口径: "
                     "13:30-20:00 UTC = 美股盘中; 否则盘前/盘后(显著更薄)。"
                     "现役信号落在 14-16 UTC ⇒ 决策前必须在 14-16 UTC 复测"),
            "slip_budget_bp": args.slip_budget, "slots": args.slots, "lev": args.lev,
            "k_account": args.slots / args.lev,
            "rows": [{k: v for k, v in r.items() if k != "curve"} for r in rows],
        }
        outp.write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n  已落盘: {outp}  ({len(rows)} 标的)")

    # ---------- 容量推导 ----------
    rows_sorted = sorted(rows, key=lambda r: -(r["s15"] or 1e18))
    print("\n" + "=" * 104)
    print("【冲击曲线】金额 → 滑点(bp)   (池内最好=上限, 池内中位=典型)")
    print("=" * 104)
    print(f"  {'标的':<10}" + "".join(f"{f'${u/1000:.0f}k':>9}" for u in SIZES))
    for r in rows_sorted:
        line = f"  {r['sym']:<10}"
        for usd, sl, thru in r["curve"]:
            line += f"{(f'{sl:.1f}' if sl is not None else '吃穿'):>9}"
        print(line)

    def med(vals):
        v = sorted(x for x in vals if x)
        return v[len(v) // 2] if v else None

    med15 = med([r["s15"] for r in rows])
    best15 = rows_sorted[0]["s15"]
    worst15 = rows_sorted[-1]["s15"]
    k = args.slots / args.lev
    print("\n" + "=" * 104)
    print("【美元容量】")
    print("=" * 104)
    for tag, one in (("池内最好", best15), ("池内中位", med15), ("池内最差", worst15)):
        if one:
            print(f"  {tag}: 单笔上限 ${one:>10,.0f}  →  账户上限 ${one * k:>12,.0f}")
        else:
            print(f"  {tag}: 单笔 > $1M (需扩展档位)")
    print(f"\n  口径: 账户上限 = 单笔上限 × {args.slots} 槽 ÷ {args.lev}x = {k:.1f}×")
    print("  含义: 超过账户上限, 滑点就开始吃掉 alpha (净 +3.0bp 里本来就只剩 3bp)")
    print("  ⚠️ 这是**单次开仓**约束。若同一标的短时间内反复开仓, 实际上限更低。")

    if len(rows) >= 8:
        v = sorted(r["s15"] for r in rows if r["s15"])
        if v:
            def q(p):
                return v[min(len(v) - 1, int(p * (len(v) - 1)))]
            print("\n" + "=" * 104)
            print("【容量分布】单笔上限 (滑点达 %.1fbp 的金额)" % args.slip_budget)
            print("=" * 104)
            for p in (0.05, 0.25, 0.50, 0.75, 0.90, 1.00):
                x = q(p)
                print(f"  P{p * 100:>3.0f}: 单笔 ${x:>11,.0f} → 账户 ${x * k:>13,.0f}")
            for thr in (10_000, 25_000, 50_000, 100_000, 250_000, 1_000_000):
                n = sum(1 for x in v if x >= thr)
                print(f"  能承接单笔 ${thr:>9,} 的标的: {n:>3}/{len(v)} "
                      f"({n / len(v):>5.1%})")
            print("\n  ⭐ 读法: 选股器是**在池子里选**的 —— 若池内含薄盘口标的,")
            print("     实际容量由**最薄的那个**决定 (木桶效应), 不是中位数。")
    print("=" * 104)
    return 0


if __name__ == "__main__":
    sys.exit(main())
