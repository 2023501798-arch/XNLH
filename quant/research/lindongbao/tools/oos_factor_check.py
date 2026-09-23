#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""候选真因子的样本内外稳健性检验
对通过真伪检验的因子, 分别在 全样本/训练段(前70%)/OOS段(后30%) 评估,
判断其预测力是"真 alpha"还是"样本期风格暴露"。
"""
import sys
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from factor_miner import (
    FACTOR_REGISTRY, load_universe, load_ohlcv, evaluate_factor,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

H = 3
TRAIN_FRAC = 0.7

# 通过真伪检验的因子 (来自 auth_scan)
CANDIDATES = [
    "atr_pct_48", "atr_pct_24", "atr_pct_12", "atr_pct_6",
    "vol_48", "vol_24", "vol_12",
    "hl_range_48", "hl_range_24", "hl_range_12", "hl_range_6",
    "upper_shadow_12", "upper_shadow_6", "upper_shadow_48",
    "lower_shadow_48", "lower_shadow_24",
    "rel_strength_24", "vp_trend_48", "vp_trend_24",
]

data: Dict[str, pd.DataFrame] = {}
for sym in load_universe():
    df = load_ohlcv(sym)
    if not df.empty:
        data[sym] = df

all_ts = sorted(set().union(*[set(df["ts"]) for df in data.values()]))
cut = all_ts[int(len(all_ts) * TRAIN_FRAC)]
train_data = {s: df[df["ts"] < cut] for s, df in data.items() if (df["ts"] < cut).any()}
oos_data = {s: df[df["ts"] >= cut] for s, df in data.items() if (df["ts"] >= cut).any()}
print(f"标的: {len(data)}  训练bars: {len(all_ts[:all_ts.index(cut)])}  "
      f"OOSbars: {len(all_ts[all_ts.index(cut):])}\n")

rows = []
for name in CANDIDATES:
    if name not in FACTOR_REGISTRY:
        continue
    func, params = FACTOR_REGISTRY[name]
    r_all = evaluate_factor(name, func, params, data, [H], 5)
    r_tr = evaluate_factor(name, func, params, train_data, [H], 5)
    r_oo = evaluate_factor(name, func, params, oos_data, [H], 5)
    if not r_all:
        continue
    rows.append({
        "factor": name,
        "ic_all": r_all["cs_ic"], "ic_tr": r_tr["cs_ic"] if r_tr else np.nan,
        "ic_oo": r_oo["cs_ic"] if r_oo else np.nan,
        "ls_all": r_all["ls_ret"],
        "ls_tr": r_tr["ls_ret"] if r_tr else np.nan,
        "ls_oo": r_oo["ls_ret"] if r_oo else np.nan,
        "turn": r_all["ls_turn"],
    })

df = pd.DataFrame(rows)
df["oo_ratio"] = df["ic_oo"] / df["ic_all"]
df = df.sort_values("ic_all", key=lambda s: s.abs(), ascending=False)

print(f"{'因子':<18} {'IC全':>8} {'IC训':>8} {'IC_OOS':>8} {'OOS/全':>8}   "
      f"{'净全':>9} {'净训':>9} {'净OOS':>9} {'换手':>6}")
print("-" * 100)
for _, r in df.iterrows():
    flag = " ✅" if (np.isfinite(r["ic_oo"]) and r["ic_oo"] * r["ic_all"] > 0
                    and abs(r["ic_oo"]) > 0.005) else " ❌"
    print(f"{r['factor']:<18} {r['ic_all']:>+8.4f} {r['ic_tr']:>+8.4f} "
          f"{r['ic_oo']:>+8.4f} {r['oo_ratio']:>7.0%}   "
          f"{r['ls_all']:>+9.5f} {r['ls_tr']:>+9.5f} {r['ls_oo']:>+9.5f} "
          f"{r['turn']:>6.3f}{flag}")

print("\n✅ = OOS 与全样本同向 且 |IC_OOS|>0.005 (样本外仍有效)")
print("❌ = 样本外失效/反向")

n_ok = int((df["ic_oo"] * df["ic_all"] > 0).sum())
print(f"\n样本外同向的因子: {n_ok}/{len(df)}")