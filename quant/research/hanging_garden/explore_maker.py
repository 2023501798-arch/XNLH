#!/usr/bin/env python3
"""
做市视角: 挂单被成交后, 会不会亏? (逆向选择成本)
方法:
  在 t 时刻按状态条件在 bid1 或 ask1 挂单
  若 t+1..t+k 内 盘口 ask1 <= 我的买价 (或 bid1 >= 我的卖价) 视为成交
  成交后, 测 mid 相对成交价的漂移 (正向=赚, 反向=逆向选择亏)
  净收益 = 漂移 - maker双边费(0.58)   [双向都挂则各算一次]
"""
import gzip
import json
import math
import os
import statistics as st
from collections import defaultdict

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "l2_market", "SNDK")
FEE_MAKER2 = 0.58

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
    if not b or not a or b[0][1] + a[0][1] <= 0:
        continue
    bs1, as1 = b[0][1], a[0][1]
    seq.append({
        "et": r["event_time"], "mid": r["mid"],
        "bid1": b[0][0], "ask1": a[0][0],
        "bid1s": bs1, "ask1s": as1,
        "imb1": (bs1 - as1) / (bs1 + as1),
        "sp": r.get("sp_bps", 0.0),
    })

print(f"主时段样本: {len(seq):,}")
n = len(seq)


def same_min(i, j):
    return seq[i]["et"][:16] == seq[j]["et"][:16]


# ---- 成交判定: 挂在 bid1 的买单, 后续 k 条内若 ask1 跌到 <= 挂单价 => 被吃穿成交
def sim_quote(side, k_fill, k_hold, cond=None):
    """
    side=+1 挂买单(bid1) / -1 挂卖单(ask1)
    返回 (成交次数, 成交后到 k_hold 条的漂移 bp 列表)
    """
    fills = 0
    drifts = []
    i = 0
    while i < n - 1:
        s = seq[i]
        if cond is not None and not cond(s):
            i += 1
            continue
        px = s["bid1"] if side > 0 else s["ask1"]
        # 找成交
        filled_at = None
        for j in range(i + 1, min(i + 1 + k_fill, n)):
            if not same_min(i, j):
                break
            if side > 0 and seq[j]["ask1"] <= px:
                filled_at = j
                break
            if side < 0 and seq[j]["bid1"] >= px:
                filled_at = j
                break
        if filled_at is None:
            i += 1
            continue
        fills += 1
        # 成交后持有 k_hold 条的漂移 (多头看涨赚, 空头看跌赚)
        tgt = filled_at + k_hold
        if tgt < n and same_min(filled_at, tgt) and seq[tgt]["mid"] > 0 and px > 0:
            dr = math.log(seq[tgt]["mid"] / px) * 1e4
            drifts.append(side * dr)
        i = filled_at + k_hold  # 不重叠
    return fills, drifts


print(f"\n{'='*94}")
print("  挂单成交后的漂移 (bp) —— 正=赚, 负=被逆向选择")
print(f"  挂单价=bid1/ask1, 费=maker双边 {FEE_MAKER2}bp")
print(f"{'='*94}")

CONDS = [
    ("无条件 (全时段挂)", None),
    ("imb>=0.8 (买盘厚)", lambda s: s["imb1"] >= 0.8),
    ("imb<=-0.8 (卖盘厚)", lambda s: s["imb1"] <= -0.8),
    ("|imb|<=0.2 (均衡)", lambda s: abs(s["imb1"]) <= 0.2),
    ("价差>=1.2bp (走阔)", lambda s: s["sp"] >= 1.2),
    ("价差<=0.66bp (常态)", lambda s: s["sp"] <= 0.66),
]

for KF, KH in ((1, 1), (2, 2), (3, 3)):
    print(f"\n  --- 挂单存活 {KF} 条内成交, 持有 {KH} 条 ---")
    print(f"  {'条件':<22s} {'方向':<6s} {'成交数':>7s} {'成交率':>7s} {'漂移中位':>9s} {'漂移均值':>9s} {'扣费后':>8s}")
    for label, cond in CONDS:
        for side, snm in ((1, "挂买单"), (-1, "挂卖单")):
            f, d = sim_quote(side, KF, KH, cond)
            if not d:
                print(f"  {label:<22s} {snm:<6s} {f:>7d}      -         -         -        -")
                continue
            med = st.median(d)
            mean = st.mean(d)
            print(f"  {label:<22s} {snm:<6s} {f:>7d} {f/(n/2)*100:>6.1f}% {med:>+9.3f} {mean:>+9.3f} {mean-FEE_MAKER2:>+8.3f}")

# ---- 双向同时挂 (做市商模式): 每轮挂两边, 两边都可能成交
print(f"\n{'='*94}")
print("  双向挂单 (做市商模式): 两边同时挂, 各算各的")
print(f"{'='*94}")
for label, cond in CONDS:
    tot = 0
    allp = []
    for side in (1, -1):
        f, d = sim_quote(side, 2, 2, cond)
        tot += f
        allp.extend(d)
    if allp:
        m = st.mean(allp)
        print(f"  {label:<22s} 成交 {tot:>6d} 次   漂移均值 {m:+7.3f}bp   扣双边maker费 {m-FEE_MAKER2:+7.3f}bp")
        # 加价差收益: 若能双边都成交, 每对赚一个价差
        sp_med = sorted(s["sp"] for s in seq if s["sp"] > 0)
        spm = sp_med[len(sp_med)//2]
        print(f"  {'':22s} 若一对完整成交则另赚价差 {spm:.2f}bp → 合计 {m - FEE_MAKER2 + spm:+7.3f}bp")

# ---- 挂单深度: 挂在 bid1 还是 bid2 更好?
print(f"\n{'='*94}")
print("  挂单队列位置 (挂 bid1 vs 挂深一档)  —— 用后续是否有更低价成交近似")
print(f"{'='*94}")
print("\n=== 完成 ===")
