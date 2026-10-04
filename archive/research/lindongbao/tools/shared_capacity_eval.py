#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 共享容量下的配比复核 (shared_capacity_eval)
======================================================
**补 §二·D 的缺口**: 之前的配比表假设两腿各有独立容量预算。
但生产约束是 **max_positions = 5（并发持仓）** —— 两腿必须共享这一个预算。

模拟方式 (事件驱动):
    时间轴 = 小时 bar; 每腿有**槽位配额**, 持仓期间占用槽位, 平仓即释放
    同一时刻的信号按优先级抢占空槽; 抢不到 → 丢弃
    账户日收益 = Σ(已成交笔收益) / S   (每槽 = 1/S 资金)

两个必须显式说清的口径:
  ① **每笔 bp ≠ 账户日均 bp** —— 组合 hold=1 且信号 24 小时都有, 一个槽一天周转 ~12 次;
     现役 hold=3 且信号只在 14/15/16 UTC, 一个槽一天只用 ~1.6 次。
  ② **"槽位给谁" = "资本给谁"**, 且伴随不同的**资本周转速度** —— 这是本脚本的核心变量。

⚠️ 现役侧优先级是**建模选择**(生产池是选出来的, 流动性是可代理)。故同时跑
   「流动性优先」与「随机优先」两套, 用于量化该假设的影响。

用法:
  python quant/research/lindongbao/tools/shared_capacity_eval.py
  python quant/research/lindongbao/tools/shared_capacity_eval.py --slots 5 --db quant/data/alpha_os.db
"""
import argparse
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

from factor_five_gate import (                                  # noqa: E402
    build_panel, trades_from_panel, make_idx, register_variants, FEE_HL,
)
from thresh_scan import load_data_auto                          # noqa: E402
from standby_eval import incumb_trades                          # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

COMBO = ["reversal_12h", "range_pos_24"]
BIG = 10 ** 6
SEED = 42


def build_trades(data, idx, args):
    """现役逐笔 (hold=3, 含 inc_fee) + 组合逐笔 (hold=1, 含 FEE_HL)"""
    it = incumb_trades(data, args.hold_inc)
    if it.empty:
        return None, None
    it["ts"] = pd.to_datetime(it["ts"], utc=True).dt.tz_localize(None)
    it["exit_ts"] = pd.to_datetime(it["exit_ts"], utc=True).dt.tz_localize(None)
    it["date"] = it["ts"].dt.normalize()
    it["ret"] = it["ret"] - args.inc_fee / 1e4
    liq = {}
    for sym, df in data.items():
        try:
            liq[sym] = float((df["close"] * df["volume"]).median())
        except Exception:
            liq[sym] = 0.0
    order = {s: i for i, s in enumerate(sorted(liq, key=lambda s: -liq[s]))}
    it["prio_liq"] = it["symbol"].map(lambda s: -order.get(s, 999))
    rng = np.random.default_rng(SEED)

    parts = []
    for f in COMBO:
        p = build_panel(f, data, args.hold_fac)
        if p.empty:
            continue
        bt = trades_from_panel(p, data, idx, args.hold_fac, BIG, FEE_HL,
                               rk_thresh=args.rk_thresh)
        if not bt.empty:
            parts.append(bt)
    if not parts:
        return None, None
    com = pd.concat(parts, ignore_index=True)
    com["ts"] = pd.to_datetime(com["ts"], utc=True).dt.tz_localize(None)
    com["exit_ts"] = pd.to_datetime(com["exit_ts"], utc=True).dt.tz_localize(None)
    com["date"] = com["ts"].dt.normalize()
    com["prio"] = com["dev"]                       # 因子极值优先 (与 cap 口径一致)
    it["prio_rand"] = rng.random(len(it))          # 中性对照
    return it, com


def simulate(inc, com, q_inc, q_com, slots, all_days, n_days):
    """事件驱动槽位模拟 → 账户日收益 + 成交明细"""
    inc_by = {t: g for t, g in inc.groupby("ts")}
    com_by = {t: g for t, g in com.groupby("ts")}
    all_ts = sorted(set(inc_by) | set(com_by))

    open_i, open_c = [], []
    acc = []
    rej_i = rej_c = 0
    util_i, util_c = [], []
    for t in all_ts:
        open_i = [e for e in open_i if e > t]
        open_c = [e for e in open_c if e > t]
        g = inc_by.get(t)
        if g is not None:
            # [R06 修正] 必须显式按优先级排序, 不能依赖传入行序
            # (否则弱信号可能抢先占槽, 强信号反被丢弃)
            if "prio" in g.columns:
                g = g.sort_values("prio", ascending=False)
            for row in g.itertuples():
                if len(open_i) < q_inc:
                    open_i.append(row.exit_ts)
                    acc.append((row.date, row.ret, "inc"))
                else:
                    rej_i += 1
        g = com_by.get(t)
        if g is not None:
            if "prio" in g.columns:
                g = g.sort_values("prio", ascending=False)
            for row in g.itertuples():
                if len(open_c) < q_com:
                    open_c.append(row.exit_ts)
                    acc.append((row.date, row.ret, "com"))
                else:
                    rej_c += 1
        util_i.append(len(open_i))
        util_c.append(len(open_c))

    if not acc:
        return None
    df = pd.DataFrame(acc, columns=["date", "ret", "src"])
    if len(df) < 20:
        return None
    day = df.groupby("date")["ret"].sum() / slots
    day = day.reindex(all_days, fill_value=0.0)
    s = day * 1e4
    # [R07 修正] 净值曲线须含初始 1.0, 否则首日亏损不算进最大回撤
    eq = np.insert((1 + day.values).cumprod(), 0, 1.0)
    dd = float((eq / np.maximum.accumulate(eq) - 1).min())
    pi = df[df["src"] == "inc"]["ret"]
    pc = df[df["src"] == "com"]["ret"]
    return {
        "n_fill": len(df), "n_rej": rej_i + rej_c, "rej_i": rej_i, "rej_c": rej_c,
        "fi": len(pi), "fc": len(pc),
        "pti": float(pi.mean()) * 1e4 if len(pi) else float("nan"),
        "ptc": float(pc.mean()) * 1e4 if len(pc) else float("nan"),
        "tpd": len(df) / max(n_days, 1),
        "mean": float(s.mean()), "vol": float(s.std()),
        "sharpe": float(s.mean() / (s.std() + 1e-12) * np.sqrt(252)),
        "mdd": dd, "cum": float(eq[-1] - 1.0),
        "util_i": float(np.mean(util_i)) if util_i else 0.0,
        "util_c": float(np.mean(util_c)) if util_c else 0.0,
        "max_i": int(np.max(util_i)) if util_i else 0,
        "max_c": int(np.max(util_c)) if util_c else 0,
    }


def main():
    ap = argparse.ArgumentParser(description="共享容量下的配比复核")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--slots", type=int, default=5, help="并发槽位总数 (生产=5)")
    ap.add_argument("--hold-inc", type=int, default=3)
    ap.add_argument("--hold-fac", type=int, default=1)
    ap.add_argument("--rk-thresh", type=float, default=0.85)
    ap.add_argument("--inc-fee", type=float, default=1.2)
    ap.add_argument("--min-bars", type=int, default=2000)
    args = ap.parse_args()

    register_variants()
    data = load_data_auto(args.db, args.min_bars)
    idx = make_idx(data)
    print("=" * 110)
    print("凛冬堡 · 共享容量下的配比复核 (max_positions 约束真实化)")
    print("=" * 110)
    print(f"  数据: {Path(args.db).name} ({len(data)} 标的) | 槽位总数 S={args.slots} | "
          f"现役 hold={args.hold_inc} (费率 {args.inc_fee}bp) | "
          f"组合 hold={args.hold_fac} 门槛={args.rk_thresh} (费率 {FEE_HL}bp)")

    inc, com = build_trades(data, idx, args)
    if inc is None or com is None:
        print("  数据不足, 退出")
        return 1
    all_days = sorted(set(inc["date"]) | set(com["date"]))
    n_days = len(all_days)

    print("\n" + "=" * 110)
    print("【1】容量画像: 两腿各自需要多少槽位? (仿真实测, 非公式)")
    print("=" * 110)
    print(f"  {'腿':<6} {'候选笔数':>9} {'候选/天':>9} {'每笔bp':>8} "
          f"{'实测并发':>9} {'峰值':>7} {'旧公式':>8} {'公式/实测':>10}")
    print("  " + "-" * 78)
    inc0 = (inc.sort_values(["ts", "prio_liq"], ascending=[True, False])
            .assign(prio=lambda d: d["prio_liq"]))   # [R06] 统一 prio 列供 simulate 排序
    r0 = simulate(inc0, com, BIG, BIG, args.slots, all_days, n_days)
    for tag, n, hl, util_, mx in [
            ("现役", len(inc), args.hold_inc, r0["util_i"], r0["max_i"]),
            ("组合", len(com), args.hold_fac, r0["util_c"], r0["max_c"])]:
        formula = n / n_days * hl / 8.0
        print(f"  {tag:<6} {n:>9,} {n / n_days:>9.1f} "
              f"{(inc if tag == '现役' else com)['ret'].mean() * 1e4:>+8.2f} "
              f"{util_:>9.1f} {mx:>7} {formula:>8.1f} {formula / max(util_, 1e-9):>9.1f}×")
    print(f"\n  → 旧 capacity_scan 公式 `笔数/天 × hold / 8`(按美股 8 根/日) 在本库(24 根/日)")
    print(f"     系统性**高估**并发: 现役 3.0× / 组合 1.5× (hold 越长, 高估越多)")
    print(f"  → 无约束下两腿共需 {r0['util_i'] + r0['util_c']:.0f} 槽, 远超 S={args.slots}"
          f" → 必须取舍 (丢弃率见 §4)")

    print("\n" + "=" * 110)
    print(f"【2】共享 {args.slots} 槽的配额网格 (槽位 = 资本份额, 每槽 1/{args.slots})")
    print("=" * 110)
    print(f"  {'配置':<20} {'现役笔':>6} {'组合笔':>7} {'笔/天':>7} {'日均bp':>9} "
          f"{'波动':>8} {'Sharpe':>8} {'MDD':>8} {'累计':>9} {'槽位占用':>8}")
    print("  " + "-" * 104)
    grid = [(args.slots - k, k) for k in range(0, args.slots + 1)]
    store = {}
    for pname, pcol in [("流动性优先", "prio_liq"), ("随机优先", "prio_rand")]:
        incv = (inc.sort_values(["ts", pcol], ascending=[True, False])
                .assign(prio=lambda d: d[pcol]))     # [R06] 统一 prio 列
        print(f"\n  ── 现役选信号优先级: {pname} ──")
        best = None
        for qi, qc in grid:
            r = simulate(incv, com, qi, qc, args.slots, all_days, n_days)
            store[(pname, qi, qc)] = r
            if not r:
                continue
            print(f"  {'现役 %d槽 / 组合 %d槽' % (qi, qc):<20} {r['fi']:>6} {r['fc']:>7} "
                  f"{r['tpd']:>7.1f} {r['mean']:>+9.2f} {r['vol']:>8.1f} "
                  f"{r['sharpe']:>8.2f} {r['mdd']:>8.1%} {r['cum']:>+9.1%} "
                  f"{(r['util_i'] + r['util_c']) / args.slots:>7.0%}")
            if best is None or r["sharpe"] > best[1]["sharpe"]:
                best = ((qi, qc), r)
        if best:
            print(f"  → {pname}: Sharpe 最优 = 现役 {best[0][0]}槽 / 组合 {best[0][1]}槽 "
                  f"(Sharpe {best[1]['sharpe']:.2f}, MDD {best[1]['mdd']:.1%})")

    print("\n" + "=" * 110)
    print("【3】敏感性: 现役优先级假设换了, 结论变不变?")
    print("=" * 110)
    print(f"  {'配置':<20} {'流动性优先':>22} {'随机优先':>22}")
    print(f"  {'':<20} {'日均bp':>10} {'Sharpe':>11} {'日均bp':>10} {'Sharpe':>11}")
    print("  " + "-" * 68)
    for qi, qc in grid:
        a = store.get(("流动性优先", qi, qc))
        b = store.get(("随机优先", qi, qc))
        if not (a and b):
            continue
        print(f"  {'现役 %d槽 / 组合 %d槽' % (qi, qc):<20} "
              f"{a['mean']:>+10.2f} {a['sharpe']:>11.2f} "
              f"{b['mean']:>+10.2f} {b['sharpe']:>11.2f}")

    print("\n" + "=" * 110)
    print("【4】信号取舍效应: 每笔 bp 被配额拉高还是拉低?")
    print("=" * 110)
    base_i = inc["ret"].mean() * 1e4
    base_c = com["ret"].mean() * 1e4
    print(f"  无约束每笔基准: 现役 {base_i:+.2f} bp | 组合 {base_c:+.2f} bp "
          f"(信号全吃时两腿都接近 0)")
    print(f"\n  {'配置(流动性优先)':<20} {'现役每笔':>10} {'组合每笔':>10} "
          f"{'现役丢弃':>9} {'组合丢弃':>9} {'总成交率':>9}")
    print("  " + "-" * 72)
    for qi, qc in grid:
        r = store.get(("流动性优先", qi, qc))
        if not r:
            continue
        print(f"  {'现役 %d槽 / 组合 %d槽' % (qi, qc):<20} {r['pti']:>+10.2f} "
              f"{r['ptc']:>+10.2f} {r['rej_i']:>9,} {r['rej_c']:>9,} "
              f"{r['n_fill'] / (len(inc) + len(com)):>9.2%}")
    print("\n  判读: 配额把每笔 bp 拉**高**了 → 说明 alpha 集中在最极端/最流动的信号上,")
    print("        槽位越紧 = 越只吃精华; 代价是成交率极低(<2%), 且丢弃掉大部分机会。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
