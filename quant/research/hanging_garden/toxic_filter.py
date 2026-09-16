#!/usr/bin/env python3
"""
毒性订单流识别: 成交前的盘口特征能否预测"这次成交会有毒"(价格单边走)?
对每次买单成交打标:
  好 = HOLD 内闭环 (赚价差)      坏 = 未闭环 (价格走了)
然后用成交前的特征分组, 看好/坏比例能否被区分开
"""
import gzip
import json
import os
import statistics as st
import sys

MAXFILL = 3
HOLD = 30
SYMS = sys.argv[1].split(",") if len(sys.argv) > 1 else ["NBIS", "MRVL"]
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "l2_market")


def load(sym):
    d = os.path.join(BASE, sym)
    seq = []
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".jsonl.gz"):
            continue
        with gzip.open(os.path.join(d, fn), "rt") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if r.get("data_kind") != "l2_snapshot" or not r.get("mid") or not r.get("in_sess"):
                    continue
                b, a = r.get("bids", []), r.get("asks", [])
                if not b or not a or b[0][1] + a[0][1] <= 0:
                    continue
                bs5 = sum(s for _, s in b[:5])
                as5 = sum(s for _, s in a[:5])
                seq.append({
                    "et": r["event_time"], "mid": r["mid"], "bid1": b[0][0], "ask1": a[0][0],
                    "sp": r.get("sp_bps", 0.0),
                    "imb1": (b[0][1] - a[0][1]) / (b[0][1] + a[0][1]),
                    "imb5": (bs5 - as5) / (bs5 + as5) if bs5 + as5 > 0 else 0.0,
                    "d5": bs5 + as5,
                })
    return seq


def same(i, j, seq):
    return seq[i]["et"][:16] == seq[j]["et"][:16]


for sym in SYMS:
    seq = load(sym)
    n = len(seq)
    print(f"\n########## {sym}  (n={n:,}) ##########")

    recs = []
    i = 0
    while i < n - 1:
        s = seq[i]
        P = s["bid1"]
        sp = s["sp"]
        if P <= 0 or sp <= 0 or i < 5:
            i += 1
            continue
        hit = None
        for j in range(i + 1, min(i + 1 + MAXFILL, n)):
            if not same(i, j, seq):
                break
            if seq[j]["bid1"] < P:
                hit = j
                break
        if hit is None:
            i += 1
            continue
        Q = P * (1 + sp / 1e4)
        done = None
        for j in range(hit + 1, min(hit + 1 + HOLD, n)):
            if not same(hit, j, seq):
                break
            if seq[j]["ask1"] >= Q:
                done = j
                break
        # 特征: 成交前 3 条 (含当前条) 的盘口状态
        mom = (s["mid"] - seq[i - 3]["mid"]) / seq[i - 3]["mid"] * 1e4 if i >= 3 and seq[i - 3]["mid"] > 0 else 0.0
        dchg = (s["d5"] - seq[i - 3]["d5"]) / seq[i - 3]["d5"] * 100 if i >= 3 and seq[i - 3]["d5"] > 0 else 0.0
        recs.append({
            "good": 1 if done is not None else 0,
            "imb1": s["imb1"], "imb5": s["imb5"], "sp": sp,
            "mom": mom, "dchg": dchg,
        })
        i = (done if done is not None else min(hit + HOLD, n - 1)) + 1

    if len(recs) < 100:
        print("  样本不足")
        continue
    base_good = sum(r["good"] for r in recs) / len(recs) * 100
    print(f"  基准: 好单率 {base_good:.1f}%   n={len(recs):,}")
    print(f"  {'特征':<12s}{'分组':<16s}{'n':>7s}{'好单率':>9s}{'相对基准':>10s}{'期望收益':>11s}")
    print("  " + "-" * 66)

    for key, label in (("imb1", "1档失衡"), ("mom", "前3条动量bp"), ("sp", "价差bp"), ("dchg", "深度变化%")):
        vals = sorted(r[key] for r in recs)
        q1, q2 = vals[len(vals) // 3], vals[len(vals) * 2 // 3]
        groups = [("低", lambda x: x <= q1), ("中", lambda x: q1 < x <= q2), ("高", lambda x: x > q2)]
        for gname, cond in groups:
            sub = [r for r in recs if cond(r[key])]
            if len(sub) < 30:
                continue
            gd = sum(r["good"] for r in sub) / len(sub)
            exp = gd * 1.97 + (1 - gd) * (-6.69)
            print(f"  {label:<12s}{gname:<16s}{len(sub):>7,d}{gd*100:>8.1f}%"
                  f"{(gd*100-base_good):>+9.1f}pt{exp:>+11.2f}")
        print()

    # 组合最优过滤: 用 imb5 低 + 动量低
    print("  组合过滤尝试 (取 bad-likely 特征的对立面):")
    mvals = sorted(r["mom"] for r in recs)
    thr = mvals[len(mvals) // 3]
    keep = [r for r in recs if r["mom"] > thr]
    if keep:
        gd = sum(r["good"] for r in keep) / len(keep)
        exp = gd * 1.97 + (1 - gd) * (-6.69)
        print(f"    只做「前3条动量 > {thr:+.2f}bp」的成交: n={len(keep):,} ({len(keep)/len(recs)*100:.0f}%)"
              f"  好单率 {gd*100:.1f}%  期望 {exp:+.2f}bp")
    mvals5 = sorted(r["imb5"] for r in recs)
    thr5 = mvals5[len(mvals5) // 3]
    keep5 = [r for r in recs if r["imb5"] < thr5]
    if keep5:
        gd = sum(r["good"] for r in keep5) / len(keep5)
        exp = gd * 1.97 + (1 - gd) * (-6.69)
        print(f"    只做「5档失衡 < {thr5:+.2f}」的成交: n={len(keep5):,} ({len(keep5)/len(recs)*100:.0f}%)"
              f"  好单率 {gd*100:.1f}%  期望 {exp:+.2f}bp")
    both = [r for r in recs if r["mom"] > thr and r["imb5"] < thr5]
    if both:
        gd = sum(r["good"] for r in both) / len(both)
        exp = gd * 1.97 + (1 - gd) * (-6.69)
        print(f"    两个条件同时: n={len(both):,} ({len(both)/len(recs)*100:.0f}%)"
              f"  好单率 {gd*100:.1f}%  期望 {exp:+.2f}bp")
print("\n=== 完成 ===")
