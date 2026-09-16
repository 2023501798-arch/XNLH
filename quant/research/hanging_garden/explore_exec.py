#!/usr/bin/env python3
"""
严格版: 用真实可成交价重算失衡信号
口径A 理想mid     : mid -> mid        (上一步的乐观值)
口径B 双边taker   : 多则 ask1进 bid1出 / 空则 bid1进 ask1出
口径C 开taker平maker: 多则 ask1进 mid出 / 空则 bid1进 mid出  (平仓挂单)
另加 逐档 VWAP 滑点 (吃固定名义金额)
"""
import gzip
import json
import math
import os
import statistics as st
from collections import defaultdict

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "l2_market", "SNDK")
FEE_TAKER = 0.86
FEE_MAKER = 0.29
FEE_TAKER2 = 1.72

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
    seq.append({
        "et": r["event_time"], "mid": r["mid"],
        "bid1": b[0][0], "bid1s": b[0][1],
        "ask1": a[0][0], "ask1s": a[0][1],
        "imb1": (b[0][1] - a[0][1]) / (b[0][1] + a[0][1]),
        "bids": b, "asks": a,
        "sp": r.get("sp_bps", 0.0),
    })

print(f"主时段样本: {len(seq):,}")


def ok(i, j):
    return seq[i]["et"][:16] == seq[j]["et"][:16]


def vwap(levels, notional, side):
    """吃 notional 名义金额, 返回 VWAP。levels=[(px,sz)...], side=+1买/-1卖"""
    rem = notional
    cost = 0.0
    filled = 0.0
    for px, sz in levels:
        v = px * sz
        take = min(v, rem)
        if take <= 0:
            break
        cost += take
        filled += take / px
        rem -= take
        if rem <= 0:
            break
    if filled <= 0:
        return None, 0.0
    return cost / filled, (notional - rem) / notional  # vwap, 成交率


# 极端阈值
ims = sorted(x["imb1"] for x in seq)
p5, p95 = ims[int(len(ims) * 0.05)], ims[int(len(ims) * 0.95)]
print(f"阈值: 做多 imb1>={p95:.3f}   做空 imb1<={p5:.3f}")

NOTIONALS = [1000, 10000, 50000]
HOR = [1, 2, 5, 10]

print(f"\n{'='*100}")
print("  极端 5% 信号: 三种成交口径的净收益 (bp, 已扣对应费)")
print(f"{'='*100}")
print(f"  {'口径':<34s}" + "".join(f"{f'{h}条':>10s}" for h in HOR))
print("  " + "-" * 74)


def run(mode, notional=None):
    res = {h: [] for h in HOR}
    for i in range(len(seq)):
        im = seq[i]["imb1"]
        if im >= p95:
            side = +1
        elif im <= p5:
            side = -1
        else:
            continue
        for h in HOR:
            j = i + h
            if j >= len(seq) or not ok(i, j):
                continue
            s0, s1 = seq[i], seq[j]
            if mode == "A":
                if s0["mid"] <= 0 or s1["mid"] <= 0:
                    continue
                g = math.log(s1["mid"] / s0["mid"]) * 1e4
                fee = FEE_TAKER2 if notional is None else FEE_TAKER2
                res[h].append(side * g - fee)
            elif mode == "B":
                if side > 0:
                    ent, ext = s0["ask1"], s1["bid1"]
                else:
                    ent, ext = s0["bid1"], s1["ask1"]
                if ent <= 0 or ext <= 0:
                    continue
                g = math.log(ext / ent) * 1e4
                res[h].append(side * g - FEE_TAKER2)
            elif mode == "C":
                if side > 0:
                    ent, ext = s0["ask1"], s1["mid"]
                else:
                    ent, ext = s0["bid1"], s1["mid"]
                if ent <= 0 or ext <= 0:
                    continue
                g = math.log(ext / ent) * 1e4
                res[h].append(side * g - (FEE_TAKER + FEE_MAKER))
            elif mode == "D":
                lv_in = s0["asks"] if side > 0 else s0["bids"]
                lv_out = s1["bids"] if side > 0 else s1["asks"]
                ent, fr_in = vwap(lv_in, notional, side)
                ext, fr_out = vwap(lv_out, notional, -side)
                if ent is None or ext is None or fr_in < 1.0 or fr_out < 1.0:
                    continue
                g = math.log(ext / ent) * 1e4
                res[h].append(side * g - FEE_TAKER2)
    return {h: (st.mean(v) if v else float("nan"), len(v)) for h, v in res.items()}


label = "A 理想mid (上一步口径)"
out = run("A")
print(f"  {label:<34s}" + "".join(f"{out[h][0]:>+10.2f}" for h in HOR))
print(f"  {'  样本数':<34s}" + "".join(f"{out[h][1]:>10,d}" for h in HOR))

label = "B 双边taker (ask1进 bid1出)"
out = run("B")
print(f"  {label:<34s}" + "".join(f"{out[h][0]:>+10.2f}" for h in HOR))
print(f"  {'  样本数':<34s}" + "".join(f"{out[h][1]:>10,d}" for h in HOR))

label = "C 开taker+平maker (ask1进 mid出)"
out = run("C")
print(f"  {label:<34s}" + "".join(f"{out[h][0]:>+10.2f}" for h in HOR))
print(f"  {'  样本数':<34s}" + "".join(f"{out[h][1]:>10,d}" for h in HOR))

for N in NOTIONALS:
    label = f"D 逐档VWAP 双边taker (吃${N:,})"
    out = run("D", N)
    print(f"  {label:<34s}" + "".join(f"{out[h][0]:>+10.2f}" for h in HOR))
    print(f"  {'  样本数':<34s}" + "".join(f"{out[h][1]:>10,d}" for h in HOR))

# 拆解: 半个价差到底吃掉多少
print(f"\n{'='*100}")
print("  成本拆解")
print(f"{'='*100}")
mids = [x for x in seq if x["sp"] > 0]
sp_med = sorted(x["sp"] for x in mids)[len(mids) // 2]
print(f"  价差中位          {sp_med:6.2f} bp  (= 跨价差单边成本 {sp_med/2:.2f} bp)")
print(f"  HL taker 单边     {FEE_TAKER:6.2f} bp")
print(f"  HL maker 单边     {FEE_MAKER:6.2f} bp")
print(f"  → 双边taker 总成本 {sp_med + FEE_TAKER2:6.2f} bp")
print(f"  → 开taker平maker  {sp_med/2 + FEE_TAKER + FEE_MAKER:6.2f} bp")

# 极薄侧的比例: ask1 量 < 1000 美元 的比例
thin = sum(1 for x in seq if x["ask1s"] * x["ask1"] < 1000) / len(seq) * 100
thin_b = sum(1 for x in seq if x["bid1s"] * x["bid1"] < 1000) / len(seq) * 100
print(f"\n  盘口薄度: asks1 名义<${1000} 占 {thin:.1f}%   bids1 名义<${1000} 占 {thin_b:.1f}%")
hi = [x for x in seq if x["imb1"] >= p95]
lo = [x for x in seq if x["imb1"] <= p5]
print(f"  高失衡组 asks1 名义中位: ${sorted(x['ask1s']*x['ask1'] for x in hi)[len(hi)//2]:,.0f}")
print(f"  高失衡组 bids1 名义中位: ${sorted(x['bid1s']*x['bid1'] for x in hi)[len(hi)//2]:,.0f}")
print(f"  低失衡组 bids1 名义中位: ${sorted(x['bid1s']*x['bid1'] for x in lo)[len(lo)//2]:,.0f}")

print("\n=== 完成 ===")
