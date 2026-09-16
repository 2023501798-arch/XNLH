#!/usr/bin/env python3
"""
做市模拟修正版
(1) 成交判定改为 bid1(j) < 挂单价 (我的单被吃光), 不再用 ask1 跌穿
(2) 把 P&L 拆成两段:
      浮亏 = mid(成交时) - 挂单价      ← 成交快照必然包含的滞后
      漂移 = mid(成交+h) - mid(成交时)  ← 真正的逆向选择
(3) 对照组: 同样持有但用"随机时刻"入场 (区分信号效应与市场漂移)
    净 = 浮亏 + 漂移 - maker双边费
"""
import gzip
import json
import math
import os
import random
import statistics as st
from collections import defaultdict

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "l2_market", "SNDK")
FEE_M = 0.58

rows = []
for fn in sorted(os.listdir(DATA)):
    if not fn.endswith(".jsonl.gz"):
        continue
    with gzip.open(os.path.join(DATA, fn), "rt") as f:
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
    if not b or not a or b[0][1] + a[0][1] <= 0 or len(b) < 2:
        continue
    seq.append({
        "et": r["event_time"], "mid": r["mid"],
        "bid1": b[0][0], "ask1": a[0][0], "bid2": b[1][0],
        "bid1s": b[0][1], "ask1s": a[0][1],
        "imb1": (b[0][1] - a[0][1]) / (b[0][1] + a[0][1]),
        "sp": r.get("sp_bps", 0.0),
    })
n = len(seq)
print(f"主时段样本: {n:,}")


def same(i, j):
    return seq[i]["et"][:16] == seq[j]["et"][:16]


def run(side, level, k_fill, k_hold, cond=None, skip_hold=False):
    """side=+1 挂买单 / -1 挂卖单; level=0 挂最优档, 1 挂深一档"""
    fills, shorts, drifts, nets = [], [], [], []
    i = 0
    while i < n - 1:
        s = seq[i]
        if cond is not None and not cond(s):
            i += 1
            continue
        if side > 0:
            px = s["bid1"] if level == 0 else s["bid2"]
        else:
            px = s["ask1"] if level == 0 else None
            if px is None:
                i += 1
                continue
        if px <= 0:
            i += 1
            continue
        hit = None
        for j in range(i + 1, min(i + 1 + k_fill, n)):
            if not same(i, j):
                break
            if side > 0 and seq[j]["bid1"] < px:
                hit = j
                break
            if side < 0 and seq[j]["ask1"] > px:
                hit = j
                break
        if hit is None:
            i += 1
            continue
        if seq[hit]["mid"] > 0:
            fills.append(1)
            shorts.append((seq[hit]["mid"] - px) / px * 1e4 * (1 if side > 0 else -1))
            tgt = hit + k_hold
            if tgt < n and same(hit, tgt) and seq[tgt]["mid"] > 0:
                dr = (seq[tgt]["mid"] - seq[hit]["mid"]) / seq[hit]["mid"] * 1e4
                drifts.append(dr * (1 if side > 0 else -1))
                nets.append((seq[tgt]["mid"] - px) / px * 1e4 * (1 if side > 0 else -1) - FEE_M)
        i = hit + k_hold if not skip_hold else hit + 1
    return fills, shorts, drifts, nets


CONDS = [
    ("无条件", None),
    ("imb>=0.8", lambda s: s["imb1"] >= 0.8),
    ("imb<=-0.8", lambda s: s["imb1"] <= -0.8),
    ("|imb|<=0.2", lambda s: abs(s["imb1"]) <= 0.2),
    ("价差<=0.66", lambda s: s["sp"] <= 0.66),
    ("价差>=1.2", lambda s: s["sp"] >= 1.2),
]

for KH in (2, 5):
    print(f"\n{'='*104}")
    print(f"  持有 {KH} 条 (≈{KH*5}s)   [浮亏=成交瞬间 vs 挂单价 | 漂移=成交后 | 净=对挂单价盈亏-费]")
    print(f"{'='*104}")
    print(f"  {'条件':<14s}{'方向':<8s}{'成交':>6s}{'浮亏':>9s}{'漂移':>9s}{'净':>9s}{'净中位':>9s}{'胜率':>7s}")
    for label, cond in CONDS:
        for side, snm in ((1, "挂买单"), (-1, "挂卖单")):
            f, sh, dr, nt = run(side, 0, 3, KH, cond)
            if not nt:
                print(f"  {label:<14s}{snm:<8s}{len(f):>6d}  样本不足")
                continue
            win = sum(1 for x in nt if x > 0) / len(nt) * 100
            print(f"  {label:<14s}{snm:<8s}{len(f):>6d}{st.mean(sh):>+9.3f}{st.mean(dr):>+9.3f}"
                  f"{st.mean(nt):>+9.3f}{st.median(nt):>+9.3f}{win:>6.1f}%")

# 随机基准: 任意时刻入场, 持 KH 条
print(f"\n{'='*104}")
print("  随机基准 (不分信号, 任意点入场持有) —— 用于区分'做市效应'与'市场整体漂移'")
print(f"{'='*104}")
random.seed(42)
for KH in (2, 5):
    for side, snm in ((1, "模拟买"), (-1, "模拟卖")):
        ds = []
        for _ in range(4000):
            i = random.randrange(0, n - KH - 2)
            if not same(i, i + KH):
                continue
            if seq[i]["mid"] <= 0:
                continue
            dr = (seq[i + KH]["mid"] - seq[i]["mid"]) / seq[i]["mid"] * 1e4 * side
            ds.append(dr)
        if ds:
            print(f"  持{KH}条 {snm}: 均值 {st.mean(ds):+7.3f}bp  中位 {st.median(ds):+7.3f}bp  n={len(ds):,}")

# 深一档挂单 (只买单)
print(f"\n{'='*104}")
print("  挂深一档 (bid2) vs 挂 bid1")
print(f"{'='*104}")
print(f"  {'':14s}{'成交':>8s}{'浮亏':>10s}{'漂移':>10s}{'净':>10s}")
for lv, nm in ((0, "挂 bid1"), (1, "挂 bid2")):
    f, sh, dr, nt = run(1, lv, 3, 2, None)
    if nt:
        print(f"  {nm:<14s}{len(f):>8d}{st.mean(sh):>+10.3f}{st.mean(dr):>+10.3f}{st.mean(nt):>+10.3f}")

print("\n=== 完成 ===")
