#!/usr/bin/env python3
"""
做市命门验证: 买单成交后, 卖单能不能挂出去成交? (往返闭环)
模拟:
  1) 在 bid1 挂买单 P
  2) 被穿越成交 (bid1 < P)
  3) 立即在 (成交时 ask1) 挂卖单 Q
  4) 看后续 K 条内 是否 ask1 被穿到 >= Q  (卖单成交)
     成交 -> 往返闭环, 赚 (Q-P) - 2*maker费
     未成交 -> 在 K 条后按 mid 平掉, 算实际盈亏
输出: 闭环率 / 闭环收益 / 未闭环的亏损 / 合起来的总 P&L
"""
import gzip
import json
import math
import os
import statistics as st
import sys

SYM = sys.argv[1] if len(sys.argv) > 1 else "HOOD"
K = int(sys.argv[2]) if len(sys.argv) > 2 else 10
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "l2_market", SYM)
FEE_M2 = 0.58

rows = []
for fn in sorted(os.listdir(BASE)):
    if not fn.endswith(".jsonl.gz"):
        continue
    with gzip.open(os.path.join(BASE, fn), "rt") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("data_kind") == "l2_snapshot" and r.get("mid"):
                rows.append(r)

seq = []
for r in rows:
    if not r.get("in_sess"):
        continue
    b, a = r.get("bids", []), r.get("asks", [])
    if not b or not a or b[0][1] + a[0][1] <= 0:
        continue
    seq.append({"et": r["event_time"], "mid": r["mid"], "bid1": b[0][0], "ask1": a[0][0],
                "bid1s": b[0][1], "ask1s": a[0][1]})
n = len(seq)
print(f"########## {SYM}  往返窗口 K={K} 条 ##########")
print(f"主时段样本: {n:,}")


def same(i, j):
    return seq[i]["et"][:16] == seq[j]["et"][:16]


# ---- 买腿: 挂 bid1 -> 被穿越成交 -> 立即在 ask1 挂卖
closed, openp = 0, 0
pnl_closed, pnl_open = [], []
spread_pairs, hold_used = [], []

i = 0
while i < n - 1:
    s = seq[i]
    P = s["bid1"]
    hit = None
    for j in range(i + 1, min(i + 4, n)):
        if not same(i, j):
            break
        if seq[j]["bid1"] < P:
            hit = j
            break
    if hit is None or P <= 0:
        i += 1
        continue
    Q = seq[hit]["ask1"]
    if Q <= 0:
        i += 1
        continue
    # 找卖腿成交
    done = None
    for j in range(hit + 1, min(hit + 1 + K, n)):
        if not same(hit, j):
            break
        if seq[j]["ask1"] > Q:
            done = j
            break
    if done is not None:
        closed += 1
        pnl_closed.append((Q - P) / P * 1e4 - FEE_M2)
        spread_pairs.append((Q - P) / P * 1e4)
        hold_used.append(done - hit)
    else:
        openp += 1
        tgt = min(hit + K, n - 1)
        if seq[tgt]["mid"] > 0:
            pnl_open.append((seq[tgt]["mid"] - P) / P * 1e4 - FEE_M2)
    i = (done if done else hit + K) + 1

tot = closed + openp
print(f"\n  买腿成交次数: {tot:,}")
print(f"  卖腿闭环: {closed:,} ({closed/tot*100:.1f}%)    未闭环: {openp:,} ({openp/tot*100:.1f}%)")
if pnl_closed:
    print(f"\n  闭环部分: 价差收入 {st.mean(spread_pairs):+.3f}bp  净 {st.mean(pnl_closed):+.3f}bp  "
          f"耗时中位 {st.median(hold_used):.0f}条  胜率 {sum(1 for x in pnl_closed if x>0)/len(pnl_closed)*100:.1f}%")
if pnl_open:
    print(f"  未闭环部分(持{K}条后按mid平): 净 {st.mean(pnl_open):+.3f}bp  "
          f"胜率 {sum(1 for x in pnl_open if x>0)/len(pnl_open)*100:.1f}%")
allp = pnl_closed + pnl_open
if allp:
    print(f"\n  >>> 综合: 每笔平均 {st.mean(allp):+.3f}bp   中位 {st.median(allp):+.3f}bp   "
          f"样本 {len(allp):,}   胜率 {sum(1 for x in allp if x>0)/len(allp)*100:.1f}%")
    print(f"  >>> 若单笔容量按 ask1 名义中位估计:")
    no = sorted(seq[i]["ask1s"] * seq[i]["ask1"] for i in range(n))
    print(f"      ask1 名义中位 ${no[n//2]:,.0f}  → 每笔期望 ${st.mean(allp)/1e4*no[n//2]:.3f}")
