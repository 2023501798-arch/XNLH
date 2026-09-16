#!/usr/bin/env python3
"""
20 标的横截面扫描: 谁的价差能吃得起 HL 的费?
产出: sp_bps 分布 / 事件密度 / 容量线索 / 费率比 排名
"""
import gzip
import json
import os
import statistics as st
from collections import defaultdict

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "l2_market")
FEE_M2 = 0.58   # maker 双边
FEE_T2 = 1.72   # taker 双边

syms = sorted(d for d in os.listdir(BASE) if os.path.isdir(os.path.join(BASE, d)))
res = []

for sym in syms:
    d = os.path.join(BASE, sym)
    files = sorted(f for f in os.listdir(d) if f.endswith(".jsonl.gz"))
    if not files:
        continue
    n = 0
    sp_all, sp_sess, notional_a, notional_b = [], [], [], []
    per_hour = defaultdict(int)
    mkt = ""
    insess = 0
    for fn in files:
        try:
            with gzip.open(os.path.join(d, fn), "rt") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        r = json.loads(line)
                    except Exception:
                        continue
                    if r.get("data_kind") != "l2_snapshot":
                        continue
                    n += 1
                    et = r.get("event_time", "")
                    per_hour[et[:13]] += 1
                    if not mkt:
                        mkt = r.get("mkt", "")
                    sp = r.get("sp_bps")
                    if sp is None:
                        continue
                    sp_all.append(sp)
                    if r.get("in_sess"):
                        insess += 1
                        sp_sess.append(sp)
                        a = r.get("asks", [])
                        b = r.get("bids", [])
                        if a:
                            notional_a.append(a[0][0] * a[0][1])
                        if b:
                            notional_b.append(b[0][0] * b[0][1])
        except Exception:
            continue
    if not sp_all:
        continue
    hc = sorted(per_hour.values())
    q = lambda v, p: sorted(v)[min(len(v) - 1, int(len(v) * p))]

    def fmt(v, p):
        return q(v, p) if v else float("nan")

    src = sp_sess if len(sp_sess) > 200 else sp_all
    res.append({
        "sym": sym, "mkt": mkt, "n": n, "shards": len(files),
        "per_hour": hc[len(hc) // 2] if hc else 0,
        "sp_med": fmt(src, .5), "sp_p75": fmt(src, .75), "sp_p90": fmt(src, .90),
        "insess_pct": insess / n * 100,
        "not_a": fmt(notional_a, .5) if notional_a else 0,
        "not_b": fmt(notional_b, .5) if notional_b else 0,
    })

print(f"{'='*118}")
print("  20 标的价差横截面  (sp_bps 取主时段, 无主时段样本则取全样本)")
print(f"{'='*118}")
print(f"  {'标的':<7s}{'市场':<4s}{'记录数':>8s}{'条/时':>7s}{'主时段%':>8s}"
      f"{'sp中位':>8s}{'sp_p75':>8s}{'sp_p90':>8s}"
      f"{'÷maker0.58':>11s}{'÷taker1.72':>11s}{'ask1名义':>11s}")

for r in sorted(res, key=lambda x: -x["sp_med"]):
    ratio_m = r["sp_med"] / FEE_M2 if FEE_M2 else 0
    ratio_t = r["sp_med"] / FEE_T2 if FEE_T2 else 0
    flag = ""
    if ratio_m >= 3:
        flag = "  ★"
    elif ratio_m >= 1.5:
        flag = "  ·"
    print(f"  {r['sym']:<7s}{r['mkt']:<4s}{r['n']:>8,d}{r['per_hour']:>7d}{r['insess_pct']:>7.1f}%"
          f"{r['sp_med']:>8.2f}{r['sp_p75']:>8.2f}{r['sp_p90']:>8.2f}"
          f"{ratio_m:>10.2f}x{ratio_t:>10.2f}x{r['not_a']:>10,.0f}{flag}")

print(f"\n{'='*118}")
print("  分市场统计")
print(f"{'='*118}")
for mk in sorted(set(r["mkt"] for r in res)):
    sub = [r for r in res if r["mkt"] == mk]
    if not sub:
        continue
    ms = st.median([r["sp_med"] for r in sub])
    print(f"  {mk}: {len(sub)} 只   价差中位 {ms:.2f}bp   ÷maker费 {ms/FEE_M2:.2f}x   "
          f"÷taker费 {ms/FEE_T2:.2f}x")

print(f"\n  判据: 价差 ÷ maker双边费(0.58bp) > 2 才有做市空间; ÷ taker双边(1.72bp) > 1 才够吃单")
print(f"  ★ = 比值>=3   · = 比值>=1.5")
print("\n=== 完成 ===")
