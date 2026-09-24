#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 置信区间工具 (bootstrap_ci)
======================================
**动机（坑 13）**：同一条现役代理腿，重叠窗口从 139 天换到 162 天，
Sharpe 就从 2.02 掉到 0.93 —— 说明**点估计毫无意义，必须带不确定度**。

**方法**：**循环分块 bootstrap**（circular block bootstrap）
  - 块长默认 5 天 —— 保留日收益的自相关/波动聚集，比 i.i.d. 重采样诚实
  - 2000 次重采样 → 均值 / Sharpe / MDD 的 95% 区间

**回答的三个问题**：
  1. 现役代理的 Sharpe **区间**是多少？（点估计 0.93 到底意味着什么）
  2. 底仓的 Sharpe 区间？两者**相关性的区间**？
  3. **"加 20% 底仓提升 Sharpe" 这个改善，落在噪声里没有？**（关键）

用法:
  python quant/research/lindongbao/tools/bootstrap_ci.py
  python quant/research/lindongbao/tools/bootstrap_ci.py --sma 0 --n 4000 --block 5
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
_QUANT = _HERE.parents[2]
for _p in [str(_QUANT), str(_HERE.parent), str(_HERE)]:
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)
# ── research 结构层垫片 (2026-09-21 分层搬迁注入): 跨目录兄弟模块裸名可解析 ──
import pathlib as _pl
_RSEARCH = _pl.Path(__file__).resolve().parent
while _RSEARCH.name != "research" and _RSEARCH != _RSEARCH.parent:
    _RSEARCH = _RSEARCH.parent
for _sub in ("", "lindongbao", "hanging_garden", "lindongbao/tools", "lindongbao/studies",
             "hanging_garden/tools", "hanging_garden/studies"):
    _cand = (_RSEARCH / _sub) if _sub else _RSEARCH
    _sp = str(_cand)
    if _cand.is_dir() and _sp not in sys.path:
        sys.path.insert(0, _sp)
# ── 垫片结束 ──

from sleeve_portfolio_eval import (                            # noqa: E402
    load_table, sleeve_daily, INC_FEE_BP, stats,
)
from standby_eval import incumb_trades                         # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def circ_blocks(n, block, rng):
    """循环分块索引"""
    nblk = int(np.ceil(n / block))
    starts = rng.integers(0, n, nblk)
    idx = np.concatenate([(np.arange(s, s + block) % n) for s in starts])
    return idx[:n]


def boot(x, block, n_boot, rng):
    """返回 (means, sharpes, mdds)"""
    x = np.asarray(x, dtype=float)
    m, s, d = [], [], []
    for _ in range(n_boot):
        y = x[circ_blocks(len(x), block, rng)]
        sd = y.std() + 1e-12
        m.append(y.mean())
        s.append(y.mean() / sd * np.sqrt(252))
        eq = np.insert((1 + y).cumprod(), 0, 1.0)
        d.append((eq / np.maximum.accumulate(eq) - 1).min())
    return np.array(m), np.array(s), np.array(d)


def ci(a, lo=2.5, hi=97.5):
    return np.percentile(a, lo), np.percentile(a, 50), np.percentile(a, hi)


def fmt(name, arr, unit="", scale=1.0):
    a, b, c = ci(arr)
    return (f"  {name:<26} {b * scale:>+9.2f}{unit}   "
            f"[{a * scale:>+8.2f}, {c * scale:>+8.2f}]")


def main():
    ap = argparse.ArgumentParser(description="置信区间 (循环分块 bootstrap)")
    ap.add_argument("--db", default="alpha_os.db")
    ap.add_argument("--table-1h", default="ohlcv_1h")
    ap.add_argument("--min-bars-1h", type=int, default=2000)
    ap.add_argument("--sleeve-db", default="hyperliquid_1h.db")
    ap.add_argument("--sleeve-table", default="ohlcv_1h")
    ap.add_argument("--min-sleeve-bars", type=int, default=3000)
    ap.add_argument("--sma", type=int, default=0)
    ap.add_argument("--block", type=int, default=5)
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    # ---- 两条腿 ----
    h1 = load_table(args.db, args.table_1h, args.min_bars_1h)
    it = incumb_trades(h1, 3)
    it["date"] = pd.to_datetime(it["ts"]).dt.tz_localize(None).dt.normalize()
    it["net"] = it["ret"] - INC_FEE_BP / 1e4
    inc = it.groupby("date")["net"].mean()
    if inc.index.tz is not None:
        inc.index = inc.index.tz_localize(None)

    d1 = load_table(args.sleeve_db, args.sleeve_table, args.min_sleeve_bars,
                    with_volume=False)
    if not d1:
        print(f"❌ 底仓为空: {args.sleeve_db}.{args.sleeve_table} 在 "
              f"--min-sleeve-bars {args.min_sleeve_bars} 下无标的 "
              f"(日线表请用 ~1000, 小时表用 ~3000)")
        return 1
    wide = pd.DataFrame({s: g.set_index("ts")["close"] for s, g in d1.items()}).sort_index()
    if wide.empty:
        print("❌ 底仓宽表为空")
        return 1
    if wide.index.tz is not None:
        wide.index = wide.index.tz_localize(None)
    wide = wide.loc[:, wide.notna().sum() >= args.min_sleeve_bars]
    if len(wide) > 2 and (wide.index[1] - wide.index[0]) < pd.Timedelta("20h"):
        wide = wide.resample("1D").last()
        wide = wide.loc[wide.notna().any(axis=1)]
        wide = wide.loc[:, wide.notna().mean() >= 0.5]
    slv = sleeve_daily(wide, args.sma)

    df = pd.DataFrame({"inc": inc, "slv": slv}).dropna()
    print("=" * 92)
    print(f"凛冬堡 · 置信区间 (循环分块 bootstrap, block={args.block} 天, n={args.n})")
    print("=" * 92)
    print(f"  重叠窗口 {df.index.min().date()} → {df.index.max().date()} "
          f"= {len(df)} 天 / {len(df) / 21:.1f} 个月")

    i, s = df["inc"].values, df["slv"].values
    mi, si, di = boot(i, args.block, args.n, rng)
    ms, ss, ds = boot(s, args.block, args.n, rng)
    print(f"\n【1】单腿 (括号 = 95% 区间)")
    print(fmt("现役代理 日均(bp)", mi, "bp", 1e4))
    print(fmt("现役代理 Sharpe", si))
    print(fmt("现役代理 MDD", di, "", 1.0))
    print(fmt("底仓 日均(bp)", ms, "bp", 1e4))
    print(fmt("底仓 Sharpe", ss))
    print(fmt("底仓 MDD", ds, "", 1.0))

    # ---- 相关性区间 ----
    cors = []
    for _ in range(args.n):
        k = circ_blocks(len(df), args.block, rng)
        cors.append(np.corrcoef(i[k], s[k])[0, 1])
    a, b, c = ci(np.array(cors))
    print(f"\n  相关性                      {b:>+9.3f}      [{a:>+8.3f}, {c:>+8.3f}]")

    # ---- 组合: 改善是否落在噪声里 ----
    print(f"\n【2】配比改善是否显著 (核心问题)")
    print(f"  {'底仓w':>6} {'Sharpe(中位)':>13} {'95% 区间':>20} {'vs 纯现役':>12}")
    print("  " + "-" * 58)
    base_sh = si
    for w in (0.0, 0.2, 0.3, 0.5):
        mix = (1 - w) * i + w * s
        mm, sm, dd = boot(mix, args.block, args.n, rng)
        a2, b2, c2 = ci(sm)
        diff = sm - base_sh                      # 配对比: 同一重采样下的差
        da, db2, dc = ci(diff)
        sig = "✅ 显著" if da > 0 else ("❌ 含 0" if dc > 0 else "❌ 为负")
        print(f"  {w:>6.0%} {b2:>13.2f}  [{a2:>+7.2f}, {c2:>+7.2f}]  "
              f"{db2:>+6.2f} {sig}")

    print("\n" + "=" * 92)
    print("  读法: 区间宽 ⇒ 样本不够, 点估计不可用。配比改善看最后一列的符号。")
    print("=" * 92)
    return 0


if __name__ == "__main__":
    sys.exit(main())
