#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 长期底仓 —— 可执行宇宙版 (sleeve_exec_universe_eval)
===============================================================
**与前版的区别（这是关键升级）**

| | 旧 (`long_asset_eval.py`) | **本版** |
|:---|:---|:---|
| 宇宙 | 93 只"2026 年还活着的 AI/半导体股" | **HL 上真能交易的 300+ 标的** |
| 偏差性质 | **事后挑赢家**（严重） | **上市偏差**（轻，且是交易的必要条件） |
| 历史 | 4.8 年 | **可达 20+ 年**（Yahoo 长历史） |
| 可执行 | ❌ 那些标的不一定能交易 | ✅ 每个都在 HL 有 perp |

**数据**：`data/hl_spot/hl_universe_spot.csv`（`sleeve_universe_fetch.py` 产出）

**回答**：
  1. 按**资产类别**看长期趋势（指数 / 债券 / 商品 / 个股 / 加密）
  2. 等权持有整个可执行宇宙 vs 只拿"核心资产"（指数+商品+债券）—— 差别在哪
  3. 趋势过滤在**长历史**上是否仍然砍半回撤（4.8 年结论的外部验证）
  4. 离散度：等权 vs 中位标的（右尾依赖度）

用法:
  python quant/research/lindongbao/sleeve_exec_universe_eval.py
  python quant/research/lindongbao/sleeve_exec_universe_eval.py --min-years 10 --sma 12
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
CSV = _HERE / "data" / "hl_spot" / "hl_universe_spot.csv"
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CORE = ["^GSPC", "^NDX", "^RUT", "^KS200", "AGG", "IEF",
        "GC=F", "SI=F", "HG=F", "CL=F", "BZ=F", "NG=F"]


def asset_class(t: str) -> str:
    if t in CORE and t in ("AGG", "IEF"):
        return "债券"
    if t in ("^GSPC", "^NDX", "^RUT", "^KS200"):
        return "指数"
    if t in ("GC=F", "SI=F", "PL=F", "PA=F", "NG=F", "HG=F", "CL=F", "BZ=F"):
        return "商品"
    if t.endswith("=X"):
        return "外汇"
    if t.endswith("-USD"):
        return "加密"
    return "个股"


def perf(r, ann=12):
    r = r.dropna()
    if len(r) < 12:
        return None
    eq = pd.Series(np.insert((1 + r).cumprod().values, 0, 1.0))
    return dict(cagr=float(eq.iloc[-1] ** (12 / len(r)) - 1),
                vol=float(r.std() * np.sqrt(ann)),
                sharpe=float(r.mean() / (r.std() + 1e-12) * np.sqrt(ann)),
                mdd=float((eq / eq.cummax() - 1).min()), n=len(r))


def sleeve(mret, sma_n, cols=None):
    """月度再平衡等权; sma_n>0 时用 N 月均线过滤; 返回 (组合月收益, 平均持仓数)"""
    x = mret if cols is None else mret[cols]
    if sma_n and sma_n > 0:
        m = (1 + x).cumprod()  # np.insert not needed for SMA of series
        act = (m > m.rolling(sma_n).mean()).shift(1)
    else:
        act = pd.DataFrame(True, index=x.index, columns=x.columns)
    act = act & x.notna()
    return x.where(act).mean(axis=1).fillna(0.0), act.sum(axis=1).mean()


def main():
    ap = argparse.ArgumentParser(description="长期底仓 · 可执行宇宙版")
    ap.add_argument("--min-years", type=float, default=8.0, help="最少历史年数")
    ap.add_argument("--min-cover", type=float, default=0.9, help="最低覆盖度")
    ap.add_argument("--sma", type=int, default=10)
    args = ap.parse_args()

    if not CSV.exists():
        print(f"缓存不存在: {CSV}\n先跑 sleeve_universe_fetch.py --fetch")
        return 1
    df = pd.read_csv(CSV, parse_dates=["date"], usecols=["date", "close", "hl_symbol", "yahoo"])
    wide = df.pivot_table(index="date", columns="yahoo", values="close").sort_index()
    m_all = wide.resample("ME").last()
    span = (m_all.index[-1] - m_all.index[0]).days / 365.25

    # 覆盖度过滤: 在窗口内至少出现 min_cover 比例的月份
    cov = m_all.notna().mean()
    keep = cov[cov >= args.min_cover].index
    # 历史长度过滤
    yrs = (m_all[keep].notna().sum() / 12.0)
    keep = yrs[yrs >= args.min_years].index
    M = m_all[keep]
    mret = M.pct_change()
    # 再按实际有效数据过滤掉尾部不足的
    M = M.loc[:, mret.notna().sum() >= 24]
    mret = M.pct_change()

    print("=" * 100)
    print("凛冬堡 · 长期底仓 —— 可执行宇宙版 (HL 上真能交易的那些)")
    print("=" * 100)
    print(f"  缓存: {CSV.name} | 原始列 {wide.shape[1]} | 合格标的 **{M.shape[1]}** "
          f"| 窗口 {M.index[0].date()} → {M.index[-1].date()} ({span:.1f} 年)")

    cls = {c: asset_class(c) for c in M.columns}
    by_cls = {}
    for c, k in cls.items():
        by_cls.setdefault(k, []).append(c)
    print("\n  类别分布: " + " | ".join(f"{k} {len(v)}" for k, v in
                                        sorted(by_cls.items(), key=lambda kv: -len(kv[1]))))

    # ---- 变体对比 ----
    print("\n" + "=" * 100)
    print("【1】变体对比（月度再平衡，等权）")
    print("=" * 100)
    print(f"  {'变体':<34} {'年化':>9} {'波动':>9} {'Sharpe':>8} {'MDD':>9} {'持仓数':>8}")
    print("  " + "-" * 92)
    variants = [("全宇宙 · 无过滤", None, 0),
                (f"全宇宙 · {args.sma}月线过滤", None, args.sma),
                ("全宇宙 · 买持有(不再平衡)", None, -1)]
    core_cols = [c for c in M.columns if c in CORE]
    if core_cols:
        variants.append((f"核心资产({len(core_cols)}) · 无过滤", core_cols, 0))
        variants.append((f"核心资产({len(core_cols)}) · {args.sma}月线过滤", core_cols, args.sma))
    for k, cols in sorted(by_cls.items(), key=lambda kv: -len(kv[1])):
        variants.append((f"仅{k} · 无过滤", cols, 0))
        variants.append((f"仅{k} · {args.sma}月线过滤", cols, args.sma))

    rows = {}
    for label, cols, sma in variants:
        if sma == -1:                            # 买入持有: 不月度再平衡
            x = mret if cols is None else mret[cols]
            w = x.notna().div(x.notna().sum(axis=1), axis=0).iloc[24:25].iloc[0]
            w = w[w > 0]
            nav = (1 + x[w.index]).cumprod().mul(w, axis=1).sum(axis=1) / w.sum()  # np.insert
            r = nav.pct_change().dropna()
            st = perf(r)
            n_act = float(len(w))
        else:
            r, n_act = sleeve(mret, sma, cols)
            st = perf(r)
        if not st:
            continue
        rows[label] = st
        print(f"  {label:<34} {st['cagr']:>+8.1%} {st['vol']:>8.1%} "
              f"{st['sharpe']:>8.2f} {st['mdd']:>+8.1%} {n_act:>8.1f}")

    # ---- 离散度 ----
    yrs_n = len(mret.dropna(how="all")) / 12.0
    sym = ((1 + mret).prod(min_count=24) ** (1 / max(yrs_n, 1e-9)) - 1).dropna()
    print("\n" + "=" * 100)
    print("【2】标的离散度（右尾依赖度 —— 等权收益里有多少来自少数大赢家）")
    print("=" * 100)
    q = sym.quantile([0, .1, .25, .5, .75, .9, 1.0])
    print("  " + "  ".join(f"{n}:{v:+.0%}" for n, v in
                            zip(["最差", "P10", "P25", "中位", "P75", "P90", "最好"], q.values)))
    full = rows.get("全宇宙 · 无过滤")
    if full:
        print(f"  等权 {full['cagr']:+.1%} vs 中位标的 {q[0.5]:+.1%} "
              f"→ 分散化贡献 {full['cagr'] - q[0.5]:+.1%}")

    # ---- 单标的长期趋势 Top/Bottom ----
    print("\n" + "=" * 100)
    print("【3】单标的长期趋势（年化 Top15 / Bottom8）")
    print("=" * 100)
    top = sym.sort_values(ascending=False)
    for t in list(top.head(15).items()) + [("...", np.nan)] + list(top.tail(8).items()):
        if isinstance(t[1], float) and np.isnan(t[1]):
            print("   ...")
            continue
        print(f"   {t[0]:<12} [{asset_class(t[0]):<4}] {t[1]:+.1%}/年")

    if full and q is not None:
        print("\n" + "=" * 100)
        print("  读法: 宇宙是「HL 今天挂牌」的 —— 上市偏差（轻），不再是「事后挑赢家」（重）。")
        print("        但等权 vs 中位的差距仍在，说明右尾依赖依旧存在。")
        print("=" * 100)
    return 0


if __name__ == "__main__":
    sys.exit(main())
