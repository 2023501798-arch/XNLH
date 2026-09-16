#!/usr/bin/env python3
"""
把 IC 换成 bp: 盘口失衡能不能覆盖 HL 费率
地板线: 纯挂单 0.58bp / 混合 1.15bp / 纯吃单 1.72bp
"""
import gzip
import json
import math
import os
import statistics as st
from collections import defaultdict

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "l2_market", "SNDK")
FEE_MAKER2 = 0.58
FEE_MIXED = 1.15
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

# 只留主时段 (有 in_sess 标记), 且盘口完整
seq = []
for r in rows:
    if not r.get("in_sess"):
        continue
    b, a = r.get("bids", []), r.get("asks", [])
    if not b or not a:
        continue
    bs1 = b[0][1]
    as1 = a[0][1]
    bs5 = sum(s for _, s in b[:5])
    as5 = sum(s for _, s in a[:5])
    if bs5 + as5 <= 0:
        continue
    seq.append({
        "et": r["event_time"],
        "mid": r["mid"],
        "imb1": (bs1 - as1) / (bs1 + as1) if bs1 + as1 > 0 else 0.0,
        "imb5": (bs5 - as5) / (bs5 + as5),
        "sp": r.get("sp_bps", 0.0),
        "in_sess": True,
    })

print(f"主时段样本: {len(seq):,}")

# 时间连续性: 只在同分钟内连线 (避免跨分钟/跨缺口)
def ok(i, j):
    return seq[i]["et"][:16] == seq[j]["et"][:16]

# 平均事件间隔
dts = []
for i in range(1, len(seq)):
    if ok(i - 1, i):
        t1 = seq[i - 1]["et"][11:19]
        t2 = seq[i]["et"][11:19]
        a = int(t1[:2]) * 3600 + int(t1[3:5]) * 60 + int(t1[6:8])
        b = int(t2[:2]) * 3600 + int(t2[3:5]) * 60 + int(t2[6:8])
        d = b - a
        if 0 < d < 300:
            dts.append(d)
print(f"事件间隔: 中位 {sorted(dts)[len(dts)//2]}s  均值 {st.mean(dts):.2f}s  n={len(dts):,}")


def fwd(i, h):
    j = i + h
    if j >= len(seq):
        return None
    if not ok(i, j):
        return None
    if seq[i]["mid"] <= 0 or seq[j]["mid"] <= 0:
        return None
    return math.log(seq[j]["mid"] / seq[i]["mid"]) * 1e4


HORIZONS = [1, 2, 5, 10, 20]

for key, label in (("imb5", "5档失衡"), ("imb1", "1档失衡")):
    print(f"\n{'='*78}")
    print(f"  {label} → 未来收益 (bp)     [按事件条数, 1条≈{st.mean(dts):.0f}s]")
    print(f"{'='*78}")

    # 分 10 组
    vals = sorted(seq[i][key] for i in range(len(seq)))
    n = len(vals)
    cuts = [vals[int(n * k / 10)] for k in range(1, 10)]

    def grp(x):
        for k, c in enumerate(cuts):
            if x < c:
                return k
        return 9

    buckets = defaultdict(list)
    for i in range(len(seq)):
        g = grp(seq[i][key])
        row = [fwd(i, h) for h in HORIZONS]
        buckets[g].append((seq[i][key], row))

    hdr = "  组  " + "  ".join(f"{f'{h}条':>7s}" for h in HORIZONS)
    print(hdr)
    print("  " + "-" * (len(hdr) - 2))
    ext = {}
    for g in range(10):
        items = buckets[g]
        if not items:
            continue
        means = []
        for hi in range(len(HORIZONS)):
            v = [r[hi] for _, r in items if r[hi] is not None]
            means.append(st.mean(v) if v else float("nan"))
        imb_mid = st.mean([x for x, _ in items])
        ext[g] = means
        print(f"  {g:2d}  " + "  ".join(f"{m:+7.2f}" for m in means) + f"   (imb均值{imb_mid:+.2f}, n={len(items):,})")

    if 0 in ext and 9 in ext:
        print(f"\n  极差 (组9 − 组0):")
        for hi, h in enumerate(HORIZONS):
            d = ext[9][hi] - ext[0][hi]
            verdict = ""
            if hi == 0:
                if d > FEE_TAKER2:
                    verdict = f"  ✅ > 1.72 纯吃单可做 (余 {d-FEE_TAKER2:+.2f})"
                elif d > FEE_MIXED:
                    verdict = f"  ⚠️ 只能混合 (余 {d-FEE_MIXED:+.2f})"
                elif d > FEE_MAKER2:
                    verdict = f"  ⚠️ 只够挂单 (余 {d-FEE_MAKER2:+.2f})"
                else:
                    verdict = f"  ❌ 连挂单都不够 (差 {FEE_MAKER2-d:.2f})"
            print(f"    {h:3d}条: {d:+7.2f} bp{verdict}")

    # 极端组: top/bottom 5% (更接近实际触发阈值)
    try:
        p5, p95 = vals[int(n * 0.05)], vals[int(n * 0.95)]
        hi_rows = [(seq[i][key], [fwd(i, h) for h in HORIZONS]) for i in range(len(seq)) if seq[i][key] >= p95]
        lo_rows = [(seq[i][key], [fwd(i, h) for h in HORIZONS]) for i in range(len(seq)) if seq[i][key] <= p5]
        print(f"\n  极端 5% (imb≥{p95:.2f} 做多 / imb≤{p5:.2f} 做空):")
        print(f"    {'':13s}" + "  ".join(f"{f'{h}条':>7s}" for h in HORIZONS))
        for nm, rw in (("  高失衡 做多", hi_rows), ("  低失衡 做空", lo_rows)):
            ms = []
            for hi in range(len(HORIZONS)):
                v = [r[hi] for _, r in rw if r[hi] is not None]
                ms.append(st.mean(v) if v else float("nan"))
            print(f"    {nm:13s}" + "  ".join(f"{m:+7.2f}" for m in ms) + f"   n={len(rw):,}")
        # 多空合并收益
        comb = []
        for hi in range(len(HORIZONS)):
            vh = [r[hi] for _, r in hi_rows if r[hi] is not None]
            vl = [r[hi] for _, r in lo_rows if r[hi] is not None]
            if vh and vl:
                comb.append(st.mean(vh) - st.mean(vl))
            else:
                comb.append(float("nan"))
        print(f"    {'多空合并':13s}" + "  ".join(f"{m:+7.2f}" for m in comb))
        print(f"    → 扣费: " + "  ".join(
            f"{c-FEE_TAKER2:+7.2f}" for c in comb) + f"   (减 {FEE_TAKER2} taker双边)")
    except Exception as e:
        print(f"  极端组计算失败: {e}")

print("\n=== 完成 ===")
