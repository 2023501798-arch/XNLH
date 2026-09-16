#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
真实 L2 五档吃单滑点普查 —— 对比回测假设 slippage=3bp / fee_taker=5bp
=====================================================================
2026-09-16 重写。原版按「分片均匀抽样」(`files[::8][:10]`) 取数, 命中的小时恒为
**04/12/20 UTC** —— 而美股会话是 13:30–20:00 UTC, 于是 **16 只美股全部被静默丢弃**
(被 `if tot < 200: continue` 拦掉), 汇总数字实际只由 **4 只韩股** 算出。
现改为直接读 `data/l2_clean/` Parquet, 按 `in_sess` 过滤, 20 标的全覆盖。

口径
----
滑点 = (VWAP − mid) / mid × 1e4   (买单方向; 卖单对称)
覆盖 = 5 档内能否吃满目标名义
规模 = $1k / $10k / $100k
费率 = HL taker 0.86bp 单边; 回测假设 = slippage 3bp + taker 5bp = 8bp 单边
样本 = `in_sess` 且 `dt >= 09-14` (排除 09-13 采集器上线首日口径异常, 见 L2_DATA_DICT §二)
       并剔除 `flag_zero_size` (best 档量为 0 的瞬时态, 无法成交)

用法
----
python3 quant/research/hanging_garden/slippage_survey.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
PARQUET = (_HERE / "data" / "l2_clean" / "**" / "*.parquet").as_posix()

SIZES = (1000, 10000, 100000)
ASSUME_SLIP_BP = 3.0
ASSUME_FEE_BP = 5.0
HL_TAKER_BP = 0.86
FIRST_DAY = "2026-09-14"

_PX = [f"ask{i}_px" for i in range(1, 6)]
_SZ = [f"ask{i}_sz" for i in range(1, 6)]


def load() -> pd.DataFrame:
    cols = ", ".join(["sym", "mkt", "mid", "sp_bps"] + _PX + _SZ)
    con = duckdb.connect()
    df = con.execute(f"""
        SELECT {cols}
        FROM read_parquet('{PARQUET}')
        WHERE in_sess
          AND dt >= TIMESTAMP '{FIRST_DAY}'
          AND mid IS NOT NULL AND mid > 0
          AND flag_zero_size = false
    """).fetchdf()
    con.close()
    return df


def walk(px: np.ndarray, sz: np.ndarray, mid: np.ndarray,
         size: float) -> tuple[np.ndarray, np.ndarray]:
    """逐档吃满 size 名义 → 返回 (滑点 bp, 是否吃满)。"""
    n = len(mid)
    rem = np.full(n, float(size))
    cost = np.zeros(n)
    filled = np.zeros(n)
    for i in range(5):
        p, s = px[:, i], sz[:, i]
        ok = np.isfinite(p) & np.isfinite(s) & (p > 0) & (rem > 0)
        take = np.minimum(np.where(ok, p * s, 0.0), rem)
        cost += take
        filled += np.where(p > 0, take / np.where(p > 0, p, 1.0), 0.0)
        rem -= take
    slip = np.full(n, np.nan)
    good = filled > 0
    slip[good] = (cost[good] / filled[good] - mid[good]) / mid[good] * 1e4
    return slip, rem <= 1e-9


def survey(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for sym, g in df.groupby("sym", sort=True):
        if len(g) < 200:
            continue
        px = g[_PX].to_numpy(dtype=float)
        sz = g[_SZ].to_numpy(dtype=float)
        mid = g["mid"].to_numpy(dtype=float)
        rec = {"sym": sym, "mkt": g["mkt"].iloc[0], "n": len(g),
               "sp": float(np.median(g["sp_bps"].to_numpy(dtype=float)))}
        for size in SIZES:
            slip, full = walk(px, sz, mid, size)
            rec[f"s{size}"] = float(np.nanmedian(slip))
            rec[f"p90_{size}"] = float(np.nanpercentile(slip, 90))
            rec[f"c{size}"] = float(full.mean() * 100)
        rows.append(rec)
    return pd.DataFrame(rows)


def main() -> int:
    print("=" * 122)
    print("  实测吃单滑点 (bp, 对 mid) —— 5 档 VWAP, 主时段, 排除 09-13")
    print("=" * 122)

    df = load()
    if df.empty:
        print("  ❌ 无数据")
        return 1
    tab = survey(df)
    if tab.empty:
        print("  ❌ 样本不足")
        return 1

    print(f"  样本 {len(df):,} 条快照 | 标的 {len(tab)} 只 "
          f"(US {(tab['mkt'] == 'US').sum()} / KR {(tab['mkt'] == 'KR').sum()})")
    print()
    print(f"  {'标的':<7}{'市场':<5}{'价差':>7}{'样本':>8}"
          f"{'$1k':>8}{'覆盖':>7}{'$10k':>8}{'覆盖':>7}{'$100k':>9}{'覆盖':>7}"
          f"{'$1k总成本':>11}")
    print("  " + "-" * 116)
    for _, r in tab.sort_values("s1000").iterrows():
        print(f"  {r['sym']:<7}{r['mkt']:<5}{r['sp']:>7.2f}{int(r['n']):>8,}"
              f"{r['s1000']:>+8.2f}{r['c1000']:>6.0f}%"
              f"{r['s10000']:>+8.2f}{r['c10000']:>6.0f}%"
              f"{r['s100000']:>+9.2f}{r['c100000']:>6.0f}%"
              f"{r['s1000'] + HL_TAKER_BP:>+11.2f}")

    print("\n" + "=" * 122)
    print("  汇总 & 与回测假设对比")
    print("=" * 122)
    for mk in ("US", "KR", "全部"):
        sub = tab if mk == "全部" else tab[tab["mkt"] == mk]
        if sub.empty:
            continue
        print(f"  {mk:<5}{len(sub):>3} 只 | 价差中位 {sub['sp'].median():>5.2f}bp | "
              f"滑点中位 $1k {sub['s1000'].median():>+6.3f} / "
              f"$10k {sub['s10000'].median():>+6.3f} / "
              f"$100k {sub['s100000'].median():>+6.3f}bp | "
              f"$10k P90 中位 {sub['p90_10000'].median():>+6.3f}bp")
    print()
    m10 = float(tab["s10000"].median())
    print(f"  回测假设:  滑点 {ASSUME_SLIP_BP:.2f}bp + taker {ASSUME_FEE_BP:.2f}bp "
          f"= 单边 {ASSUME_SLIP_BP + ASSUME_FEE_BP:.2f}bp")
    print(f"  HL 实际:   滑点 {m10:.3f}bp + taker {HL_TAKER_BP:.2f}bp "
          f"= 单边 {m10 + HL_TAKER_BP:.2f}bp  ($10k 中位)")
    diff = (ASSUME_SLIP_BP + ASSUME_FEE_BP) - (m10 + HL_TAKER_BP)
    print(f"  → 回测比 HL 实际多计 {diff:+.2f}bp/边 (往返 {diff * 2:+.2f}bp) —— "
          f"{'回测偏保守' if diff > 0 else '回测偏乐观!'}")
    print()
    print("  提醒: 中位只反映平均成本, 不反映尾部 —— 容量判断要看 P90/P99 (上表已列 $10k P90)。")
    print("        本表按**单边吃单**算; 往返需 ×2 再叠加双边费率。")
    print("=" * 122)
    return 0


if __name__ == "__main__":
    sys.exit(main())
