# -*- coding: utf-8 -*-
"""分层合并置换检验: 机制层面单一 p 值 (各标的用自己的基线池抽 null, 按事件数加权合并)"""
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, r"D:\XNLH\quant\scratch")
from audit_predictive_power import extract_events, baseline  # noqa: E402

rng = np.random.default_rng(42)
GROUPS = {
    "美股关联 (SNDK/SPCX/MU/NVDA/SOXL)": ["SNDK", "SPCX", "MU", "NVDA", "SOXL"],
    "纯加密 (BTC/ETH)": ["BTC", "ETH"],
    "全部 7 标的": ["SNDK", "SPCX", "MU", "NVDA", "SOXL", "BTC", "ETH"],
}

data = {}
for sym in GROUPS["全部 7 标的"]:
    ev, out = extract_events(sym)
    bl = baseline(out, sym)
    pool = {1: bl.long_3h.dropna().values, -1: bl.short_3h.dropna().values}
    data[sym] = (ev, pool)

for label, syms in GROUPS.items():
    obs_total, null_totals, n_tot = 0.0, [], 0
    evs = [data[s][0] for s in syms]
    n_tot = sum(len(e) for e in evs)
    obs_total = pd.concat([e.ret_3h for e in evs]).mean()
    for _ in range(20000):
        null_vals = []
        for s in syms:
            ev, pool = data[s]
            if not len(ev):
                continue
            draws = [rng.choice(pool[d]) for d in ev.dir]
            null_vals.append(np.mean(draws) * len(ev))
        null_totals.append(np.sum(null_vals) / n_tot)
    null_totals = np.array(null_totals)
    p = (null_totals >= obs_total).mean()
    print(f"[{label}] n={n_tot}  实际 {obs_total:+.3%} | null {null_totals.mean():+.3%} ± {null_totals.std():.3%} | 单侧 p={p:.4f}")

# 空头/多头机制分别检验 (仅美股关联组)
for d, lab in [(1, "多头信号"), (-1, "空头信号")]:
    evs = [data[s][0][data[s][0].dir == d] for s in GROUPS["美股关联 (SNDK/SPCX/MU/NVDA/SOXL)"]]
    evs = [e for e in evs if len(e)]
    n_tot = sum(len(e) for e in evs)
    obs = pd.concat([e.ret_3h for e in evs]).mean()
    nulls = []
    for _ in range(20000):
        acc = []
        for e in evs:
            pool = data[e.sym.iloc[0]][1][d]
            acc.append(np.mean(rng.choice(pool, len(e))) * len(e))
        nulls.append(np.sum(acc) / n_tot)
    p = (np.array(nulls) >= obs).mean()
    print(f"[美股关联·{lab}] n={n_tot}  实际 {obs:+.3%} | null {np.mean(nulls):+.3%} | 单侧 p={p:.4f}")
