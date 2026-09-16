#!/usr/bin/env python3
"""
做市模拟 (修正版)
流程:
  1) 在 bid1 = P 挂买单 (post-only)
  2) MAXFILL 条内 bid1 < P -> 视为被成交, 持有 1 单位, 成本 P
  3) 立刻在 Q = P + 原价差 挂卖单 (不追价, 等回来)
  4) HOLD 条内若 ask1 >= Q -> 闭环, 赚完整价差
     否则 HOLD 条后按 mid 平掉 (库存止损)
成本: maker 双边 = 0.58bp (万0.29 x2)
"""
import gzip
import json
import os
import statistics as st
import sys

FEE_M2 = 0.58
MAXFILL = 3
HOLD = int(sys.argv[2]) if len(sys.argv) > 2 else 10
SYMS = sys.argv[1].split(",") if len(sys.argv) > 1 else ["NBIS", "HOOD", "MRVL", "SNDK"]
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
                seq.append({"et": r["event_time"], "mid": r["mid"],
                            "bid1": b[0][0], "ask1": a[0][0], "sp": r.get("sp_bps", 0.0)})
    return seq


def same(i, j, seq):
    return seq[i]["et"][:16] == seq[j]["et"][:16]


print(f"HOLD={HOLD} 条 (≈{HOLD*5}s)   maker双边费 {FEE_M2}bp   (买单侧)")
print(f"{'='*104}")
print(f"  {'标的':<7s}{'机会':>7s}{'成交':>7s}{'成交率':>8s}{'闭环':>7s}{'闭环率':>8s}"
      f"{'闭环净':>9s}{'未闭环净':>10s}{'综合/笔':>10s}{'闭环耗时':>9s}")

for sym in SYMS:
    seq = load(sym)
    n = len(seq)
    if n < 500:
        print(f"  {sym:<7s} 样本不足")
        continue

    opp = cl = 0
    cl_pnl, op_pnl = [], []
    cl_hold = []
    i = 0
    while i < n - 1:
        s = seq[i]
        P = s["bid1"]
        sp = s["sp"]
        if P <= 0 or sp <= 0:
            i += 1
            continue
        opp += 1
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
        cl += 0
        Q = P * (1 + sp / 1e4)
        done = None
        for j in range(hit + 1, min(hit + 1 + HOLD, n)):
            if not same(hit, j, seq):
                break
            if seq[j]["ask1"] >= Q:
                done = j
                break
        if done is not None:
            cl_pnl.append(sp - FEE_M2)
            cl_hold.append(done - hit)
            cl += 1
            i = done + 1
        else:
            t = min(hit + HOLD, n - 1)
            if seq[t]["mid"] > 0:
                op_pnl.append((seq[t]["mid"] - P) / P * 1e4 - FEE_M2)
            i = t + 1

    fills = len(cl_pnl) + len(op_pnl)
    if fills == 0:
        print(f"  {sym:<7s}{opp:>7,d}        0      -        -        -         -         -         -")
        continue
    allp = cl_pnl + op_pnl
    print(f"  {sym:<7s}{opp:>7,d}{fills:>7,d}{fills/opp*100:>7.1f}%{len(cl_pnl):>7,d}"
          f"{len(cl_pnl)/fills*100:>7.1f}%"
          f"{(st.mean(cl_pnl) if cl_pnl else float('nan')):>+9.3f}"
          f"{(st.mean(op_pnl) if op_pnl else float('nan')):>+10.3f}"
          f"{st.mean(allp):>+10.3f}"
          f"{(st.median(cl_hold) if cl_hold else float('nan')):>9.0f}")

print(f"\n  判据: 综合/笔 > 0 即可行 (已扣 maker 双边 {FEE_M2}bp)")
print("=== 完成 ===")
