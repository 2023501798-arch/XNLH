# -*- coding: utf-8 -*-
"""
补充检验: 置换检验 + 分方向超额分解 + 扣费经济学
复用 audit_predictive_power.py 的事件提取逻辑。
"""
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, r"D:\XNLH\quant\scratch")
from audit_predictive_power import extract_events, baseline  # noqa: E402

rng = np.random.default_rng(42)
FEE_RT = 0.0010          # 币安 U 本位 taker 0.05% x2
SLIP = 0.0005            # 滑点单边 0.05% (与实盘假设一致)

for sym in (sys.argv[1:] or ["SNDK", "SPCX"]):
    ev, out = extract_events(sym)
    bl = baseline(out, sym)
    # 基线窗 → 带方向的收益池 (每个窗口两条: 多/空)
    pool = pd.DataFrame({
        "date": list(bl.date) * 2,
        "dir": [1] * len(bl) + [-1] * len(bl),
        "ret3": list(bl.long_3h) + list(bl.short_3h),   # 均为该方向的实际盈亏, 不取反
    }).dropna()

    print(f"\n{'='*72}\n{sym}  事件 n={len(ev)}  基线窗 n={len(bl)}")

    # ---- 置换检验: 从"同方向同池"随机抽 n 个的均值分布 vs 实际事件均值 ----
    obs = ev.ret_3h.mean()
    null = []
    pool_by_dir = {1: pool[pool.dir == 1].ret3.values, -1: pool[pool.dir == -1].ret3.values}
    for _ in range(20000):
        vals = []
        for d in ev.dir:
            vals.append(rng.choice(pool_by_dir[d]))
        null.append(np.mean(vals))
    null = np.array(null)
    p = (null >= obs).mean()
    print(f"[置换检验 3H] 实际均值 {obs:+.3%} | 随机同方向池均值 {null.mean():+.3%} ± {null.std():.3%}")
    print(f"              单侧 p = {p:.4f}  →  {'显著异于随机' if p < 0.05 else '不能与随机区分'}")

    # ---- 分方向超额: 事件 vs 同方向无差别基线 ----
    print("[分方向超额 3H]")
    for d, lab in [(1, "多"), (-1, "空")]:
        g = ev[ev.dir == d]
        if not len(g):
            continue
        blc = bl.long_3h if d == 1 else bl.short_3h
        bl_mean = blc.mean()
        exc = g.ret_3h.mean() - bl_mean
        # 分方向置换
        obs_d = g.ret_3h.mean()
        null_d = [np.mean(rng.choice(pool_by_dir[d], len(g))) for _ in range(20000)]
        p_d = (np.array(null_d) >= obs_d).mean()
        print(f"  {lab}: n={len(g):<3} 事件 {g.ret_3h.mean():+.3%} | 无差别{lab} {bl_mean:+.3%} "
              f"| 超额 {exc:+.3%} | 胜率 {(g.ret_3h>0).mean():.0%} | 置换 p={p_d:.4f}")

    # ---- 扣费经济学 (3H 持有, 全部以 3H 收益近似结算) ----
    gross = ev.ret_3h.mean()
    net = gross - FEE_RT - SLIP
    per_event_net = net
    # 组合口径: 每交易日事件率 × 权重 (SNDK 75% / SPCX 25% 在此按各标的算)
    n_days = len(bl)
    ev_rate = len(ev) / n_days
    print(f"[扣费经济学] 毛均值 {gross:+.3%} → 净均值 {net:+.3%} (费 {FEE_RT:.2%} + 滑 {SLIP:.2%})")
    print(f"            事件率 {ev_rate:.2f} 笔/交易日, 约 {len(ev)} 笔 / {n_days} 交易日")
    print(f"            期望月频 (21 交易日): {per_event_net * ev_rate * 21:+.2%} (单标的满仓口径)")
