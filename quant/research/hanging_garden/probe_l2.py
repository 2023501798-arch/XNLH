#!/usr/bin/env python3
"""
L2 试点侦察: SNDK 82 分片
只回答三个问题:
  Q1 数据本身: 采样密度 / 覆盖 / 缺口
  Q2 价差结构: 做市能不能赚到价差 (sp_bps 分布)
  Q3 1s 自相关: 做市会不会被反杀 (回归 vs 动量)
  Q4 失衡预测力: 盘口量对下一刻有没有信息
"""
import gzip
import json
import math
import os
import statistics as st
from collections import defaultdict

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "l2_market", "SNDK")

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
            if r.get("data_kind") != "l2_snapshot":
                continue
            rows.append(r)

print(f"=== Q1 数据概况 ===")
print(f"  记录数: {len(rows):,}")
if not rows:
    raise SystemExit("无数据")

t0, t1 = rows[0]["event_time"], rows[-1]["event_time"]
print(f"  时间跨度: {t0} → {t1}")

# 时间轴: 用分片名建立真实覆盖 (分片是按小时切的)
shards = sorted(f for f in os.listdir(DATA) if f.endswith(".jsonl.gz"))
covered_hours = len(shards)
print(f"  分片数: {len(shards)}  (理论覆盖 {covered_hours} 小时)")

# 密度: 每分片条数
per_shard = defaultdict(int)
for r in rows:
    et = r["event_time"]  # 'YYYY-MM-DD HH:MM:SS'
    per_shard[et[:13]] += 1
cnts = sorted(per_shard.values())
if cnts:
    print(f"  每小时条数: 中位 {cnts[len(cnts)//2]}  min {cnts[0]}  max {cnts[-1]}  (满=3600)")
    print(f"  → 平均采样间隔: {3600/max(1,cnts[len(cnts)//2]):.2f}s")

# 会话分布
in_sess = [r for r in rows if r.get("in_sess")]
print(f"  in_sess=True: {len(in_sess):,} ({len(in_sess)/len(rows)*100:.1f}%)   False: {len(rows)-len(in_sess):,}")

# 按天分布
byday = defaultdict(int)
for r in rows:
    byday[r["event_time"][:10]] += 1
print("  按日: " + "  ".join(f"{d}={n:,}" for d, n in sorted(byday.items())))

# ---------- Q2 价差结构 ----------
print(f"\n=== Q2 价差结构 (做市收益空间) ===")


def sp_stats(sub, label):
    sp = sorted(r["sp_bps"] for r in sub if r.get("sp_bps") is not None)
    if len(sp) < 10:
        print(f"  {label}: 样本不足 ({len(sp)})")
        return None
    n = len(sp)
    q = lambda p: sp[min(n - 1, int(n * p))]
    zero = sum(1 for x in sp if x <= 1e-9) / n * 100
    print(f"  {label:16s} n={n:7,d}  中位={q(.50):6.2f}bp  p25={q(.25):6.2f}  p75={q(.75):6.2f}  p90={q(.90):6.2f}  零价差={zero:5.1f}%")
    return q(.50)


sp_stats(rows, "全样本")
sp_stats([r for r in rows if r.get("in_sess")], "主时段")
sp_stats([r for r in rows if not r.get("in_sess")], "非主时段")

# 按小时 (UTC) 看哪个时段最宽
print("  按时段 (UTC, 主时段的):")
byhour = defaultdict(list)
for r in in_sess:
    if r.get("sp_bps") is not None:
        byhour[int(r["event_time"][11:13])].append(r["sp_bps"])
for h in sorted(byhour):
    v = sorted(byhour[h])
    if len(v) > 30:
        print(f"    {h:02d}Z  中位={v[len(v)//2]:6.2f}bp  p75={v[len(v)*3//4]:6.2f}  n={len(v):6,d}")

# ---------- Q3 1s 自相关 ----------
print(f"\n=== Q3 1s 收益自相关 (回归 vs 动量) ===")
sess_rows = [r for r in rows if r.get("in_sess") and r.get("mid")]
print(f"  主时段可用点: {len(sess_rows):,}")

mid = []
ts = []
for r in sess_rows:
    mid.append(r["mid"])
    ts.append(r["event_time"])

# 只在连续段内算收益 (断点=间隔>2s 或 mid 缺失)
rets = []
gaps = 0
for i in range(1, len(mid)):
    if mid[i] <= 0 or mid[i - 1] <= 0:
        continue
    # 判断时间连续
    if ts[i][:16] == ts[i - 1][:16]:
        same_minute = True
    else:
        same_minute = False
    dt = 1  # 名义 1s
    r = math.log(mid[i] / mid[i - 1])
    rets.append(r if same_minute else 0.0)
    if not same_minute:
        gaps += 1

print(f"  抽样断点(跨分钟): {gaps}")
nz = sum(1 for r in rets if abs(r) > 1e-12)
print(f"  非零收益占比: {nz/max(1,len(rets))*100:.2f}%  (mid 实际变动频率)")


def acf(x, lag):
    n = len(x)
    if n <= lag + 10:
        return float("nan")
    a = x[:n - lag]
    b = x[lag:]
    ma, mb = st.mean(a), st.mean(b)
    num = sum((p - ma) * (q - mb) for p, q in zip(a, b))
    da = math.sqrt(sum((p - ma) ** 2 for p in a))
    db = math.sqrt(sum((q - mb) ** 2 for q in b))
    return num / (da * db) if da > 0 and db > 0 else float("nan")


if len(rets) > 100:
    for lag in (1, 2, 5, 10, 30, 60):
        a = acf(rets, lag)
        tag = ""
        if lag == 1:
            tag = "  ← 做市生死线" if a < 0 else "  ← 动量(挂单危险)"
        print(f"  ACF(lag={lag:3d}s) = {a:+.4f}{tag}")

# 分段看稳定性 (三个交易日各算一次)
print("  分日 ACF(1):")
day_rets = defaultdict(list)
prev = None
for r in sess_rows:
    d = r["event_time"][:10]
    m = r.get("mid")
    if prev is not None and prev[0] == d and m and prev[1] > 0 and m > 0:
        day_rets[d].append(math.log(m / prev[1]))
    prev = (d, m)
for d in sorted(day_rets):
    v = day_rets[d]
    if len(v) > 100:
        print(f"    {d}: n={len(v):7,d}  ACF(1)={acf(v,1):+.4f}  非零={sum(1 for x in v if abs(x)>1e-12)/len(v)*100:5.1f}%")

# ---------- Q4 盘口失衡预测力 ----------
print(f"\n=== Q4 盘口失衡 → 未来收益 ===")


def imbalance(r, levels=5):
    bs = sum(s for _, s in r.get("bids", [])[:levels])
    as_ = sum(s for _, s in r.get("asks", [])[:levels])
    if bs + as_ <= 0:
        return None
    return (bs - as_) / (bs + as_)


def microprice(r):
    b = r.get("bids", [])
    a = r.get("asks", [])
    if not b or not a:
        return None
    bp, bsz = b[0]
    ap, asz = a[0]
    if bsz + asz <= 0:
        return None
    return (bp * asz + ap * bsz) / (bsz + asz)


seq = []
for r in sess_rows:
    im = imbalance(r)
    mp = microprice(r)
    if im is not None and mp is not None and r.get("mid"):
        seq.append((r["event_time"][:16], r["event_time"], im, mp, r["mid"]))

print(f"  可用点: {len(seq):,}")

for horizon in (1, 5, 30, 60):
    xs, ys = [], []
    for i in range(len(seq) - horizon):
        if seq[i][0] != seq[i + horizon][0]:
            continue  # 跨分钟丢弃
        if seq[i][4] <= 0 or seq[i + horizon][4] <= 0:
            continue
        xs.append(seq[i][2])
        ys.append(math.log(seq[i + horizon][4] / seq[i][4]) * 1e4)  # bp
    if len(xs) < 100:
        continue
    mx, my = st.mean(xs), st.mean(ys)
    num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    dx = math.sqrt(sum((a - mx) ** 2 for a in xs))
    dy = math.sqrt(sum((b - my) ** 2 for b in ys))
    ic = num / (dx * dy) if dx > 0 and dy > 0 else float("nan")
    print(f"  IC(失衡 → 未来{horizon:3d}s 收益) = {ic:+.4f}   n={len(xs):,}")

# microprice 相对 mid 的偏移是否预示方向
xs, ys = [], []
for i in range(len(seq) - 5):
    if seq[i][0] != seq[i + 5][0]:
        continue
    if seq[i][4] <= 0:
        continue
    dev = (seq[i][3] - seq[i][4]) / seq[i][4] * 1e4  # microprice-mid, bp
    xs.append(dev)
    ys.append(math.log(seq[i + 5][4] / seq[i][4]) * 1e4)
if len(xs) > 100:
    mx, my = st.mean(xs), st.mean(ys)
    num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    dx = math.sqrt(sum((a - mx) ** 2 for a in xs))
    dy = math.sqrt(sum((b - my) ** 2 for b in ys))
    ic = num / (dx * dy) if dx > 0 and dy > 0 else float("nan")
    print(f"  IC(microprice偏移 → 未来5s) = {ic:+.4f}   n={len(xs):,}")

print("\n=== 完成 ===")
