#!/usr/bin/env python3
"""
通用标的分析: 信号(失衡) + 做市(挂单) 双视角
用法: python3 analyze_symbol.py NBIS
"""
import gzip
import json
import math
import os
import sys
import statistics as st
from collections import defaultdict

SYM = sys.argv[1] if len(sys.argv) > 1 else "NBIS"
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "l2_market", SYM)
FEE_M, FEE_T = 0.29, 0.86          # 单边
FEE_M2, FEE_T2 = 0.58, 1.72        # 双边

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
    seq.append({
        "et": r["event_time"], "mid": r["mid"],
        "bid1": b[0][0], "ask1": a[0][0], "bid1s": b[0][1], "ask1s": a[0][1],
        "imb1": (b[0][1] - a[0][1]) / (b[0][1] + a[0][1]),
        "sp": r.get("sp_bps", 0.0), "bids": b, "asks": a,
    })
n = len(seq)
print(f"########## {SYM} ##########")
print(f"主时段样本: {n:,}   价差中位: {sorted(x['sp'] for x in seq)[n//2]:.2f}bp")

dt = []
for i in range(1, n):
    if seq[i]["et"][:16] == seq[i - 1]["et"][:16]:
        t1, t2 = seq[i - 1]["et"][11:19], seq[i]["et"][11:19]
        a = int(t1[:2]) * 3600 + int(t1[3:5]) * 60 + int(t1[6:8])
        b = int(t2[:2]) * 3600 + int(t2[3:5]) * 60 + int(t2[6:8])
        if 0 < b - a < 300:
            dt.append(b - a)
if dt:
    print(f"事件间隔中位: {sorted(dt)[len(dt)//2]}s")


def same(i, j):
    return seq[i]["et"][:16] == seq[j]["et"][:16]


def vwap(levels, notional):
    rem, cost, filled = notional, 0.0, 0.0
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
    return (cost / filled if filled > 0 else None), (notional - rem) / notional


# ============ 视角一: 失衡信号 (taker) ============
ims = sorted(x["imb1"] for x in seq)
p5, p95 = ims[int(n * .05)], ims[int(n * .95)]
print(f"\n--- 信号(taker): 失衡极端5% 阈值 多>={p95:.3f} 空<={p5:.3f} ---")

for NOT in (1000, 5000, 20000):
    print(f"\n  吃单口径 VWAP ${NOT:,}   [净 = 收益 - (跨价差 + 双边taker费{FEE_T2})]")
    print(f"  {'条目':>5s}{'进出mid':>11s}{'进ask出bid':>13s}{'VWAP进 VWAP出':>15s}{'样本':>8s}")
    for h in (1, 2, 5):
        g_mid, g_cross, g_vwap = [], [], []
        for i in range(n - h):
            if not same(i, i + h):
                continue
            im = seq[i]["imb1"]
            side = 1 if im >= p95 else (-1 if im <= p5 else 0)
            if not side:
                continue
            s0, s1 = seq[i], seq[i + h]
            if s0["mid"] <= 0 or s1["mid"] <= 0:
                continue
            g_mid.append(side * math.log(s1["mid"] / s0["mid"]) * 1e4)
            if side > 0:
                ent, ext = s0["ask1"], s1["bid1"]
            else:
                ent, ext = s0["bid1"], s1["ask1"]
            if ent > 0 and ext > 0:
                g_cross.append(side * math.log(ext / ent) * 1e4)
            lv_in = s0["asks"] if side > 0 else s0["bids"]
            lv_out = s1["bids"] if side > 0 else s1["asks"]
            e2, f1 = vwap(lv_in, NOT)
            x2, f2 = vwap(lv_out, NOT)
            if e2 and x2 and f1 >= 1 and f2 >= 1:
                g_vwap.append(side * math.log(x2 / e2) * 1e4)
        if g_mid:
            print(f"  {h:>5d}{st.mean(g_mid)-FEE_T2:>+11.2f}{st.mean(g_cross)-FEE_T2:>+13.2f}"
                  f"{(st.mean(g_vwap)-FEE_T2) if g_vwap else float('nan'):>+15.2f}{len(g_mid):>8,d}")

# ============ 视角二: 做市 (maker) ============
print(f"\n--- 做市(maker): 挂单被穿越后 ---")


def maker(side, k_fill, k_hold, cond=None):
    shorts, drifts, nets = [], [], []
    i = 0
    while i < n - 1:
        s = seq[i]
        if cond is not None and not cond(s):
            i += 1
            continue
        px = s["bid1"] if side > 0 else s["ask1"]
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
            shorts.append((seq[hit]["mid"] - px) / px * 1e4 * side)
            tgt = hit + k_hold
            if tgt < n and same(hit, tgt) and seq[tgt]["mid"] > 0:
                drifts.append((seq[tgt]["mid"] - seq[hit]["mid"]) / seq[hit]["mid"] * 1e4 * side)
                nets.append((seq[tgt]["mid"] - px) / px * 1e4 * side - FEE_M2)
        i = hit + k_hold
    return shorts, drifts, nets


CONDS = [("无条件", None), ("价差<=p33", lambda s: s["sp"] <= sorted(x["sp"] for x in seq)[n // 3])]
print(f"  {'条件':<12s}{'方向':<8s}{'成交':>7s}{'浮亏':>9s}{'漂移(真逆向)':>13s}{'扣费后':>10s}{'胜率':>7s}")
for label, cond in CONDS:
    for side, snm in ((1, "挂买单"), (-1, "挂卖单")):
        for KH in (2,):
            sh, dr, nt = maker(side, 3, KH, cond)
            if nt:
                win = sum(1 for x in nt if x > 0) / len(nt) * 100
                print(f"  {label:<12s}{snm:<8s}{len(nt):>7d}{st.mean(sh):>+9.3f}{st.mean(dr):>+13.3f}"
                      f"{st.mean(nt):>+10.3f}{win:>6.1f}%")

# ---- 做市经济性: 价差收入 vs 逆向选择 vs 费 ----
sp_med = sorted(x["sp"] for x in seq)[n // 2]
_, dr_all, _ = maker(1, 3, 2, None)
_, dr_sell, _ = maker(-1, 3, 2, None)
adv = st.mean(dr_all + dr_sell) if (dr_all or dr_sell) else float("nan")
print(f"\n  做市经济性 (双边挂单, 完整赚一次价差):")
print(f"    价差收入          {sp_med:+.3f} bp")
print(f"    逆向选择(实测)     {adv:+.3f} bp   (成交后漂移, 两边平均)")
print(f"    maker 双边费       {-FEE_M2:+.3f} bp")
print(f"    ─────────────────────────")
print(f"    净                {sp_med + adv - FEE_M2:+.3f} bp")

print("\n=== 完成 ===")
