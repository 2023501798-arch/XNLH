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


def daily_perf(r, ann=251):
    """日线级绩效。

    ⚠️ 年化因子 = 251 (交易日), **不是 365** —— 本数据是仅开盘口径
       (2514 根 / 10 年 ≈ 251/年)。误用 365 会把 Sharpe 抬高 20.6%。
    """
    r = r.fillna(0.0)
    if len(r) < 60:
        return None
    eq = pd.Series(np.insert((1 + r).cumprod().to_numpy(), 0, 1.0))   # [R07]
    yrs = len(r) / ann
    return dict(cagr=float(eq.iloc[-1] ** (1 / max(yrs, 1e-9)) - 1),
                vol=float(r.std() * np.sqrt(ann)),
                sharpe=float(r.mean() / (r.std() + 1e-12) * np.sqrt(ann)),
                mdd=float((eq / eq.cummax() - 1).min()), n=len(r), ann=ann)


def daily_nav(dret, m_act):
    """把**月度 active 矩阵**广播到日频, 返回日频组合收益 (等权, 空仓记 0)。

    口径:
      - 每月的持仓集合 = 该月月初已知的月度信号 (m_act 已 shift(1), 无前视)
      - 持仓期内日频等权, 某资产当日无数据 → 从当日均值中剔除 (跨市场假期不同)
      - 当月无持仓 → 该月记 0 (空仓)
    """
    a = m_act.copy()
    a.index = a.index.to_period("M")
    a = a[~a.index.duplicated(keep="last")]
    sel = a.reindex(dret.index.to_period("M"))
    sel.index = dret.index
    sel = sel.reindex(columns=dret.columns).fillna(False)
    return dret.where(sel).mean(axis=1).fillna(0.0), sel


def sleeve(mret, sma_n, cols=None):
    """月度再平衡等权; sma_n>0 时用 N 月均线过滤; 返回 (组合月收益, 平均持仓数)"""
    x = mret if cols is None else mret[cols]
    if sma_n and sma_n > 0:
        m = pd.DataFrame(np.insert((1 + x.fillna(0)).cumprod().values, 0, 1.0, axis=0)[1:],
                         index=x.index, columns=x.columns)
        act = (m > m.rolling(sma_n).mean()).shift(1)
    else:
        act = pd.DataFrame(True, index=x.index, columns=x.columns)
    act = act & x.notna()
    return x.where(act).mean(axis=1).fillna(0.0), act.sum(axis=1).mean()


def main():
    ap = argparse.ArgumentParser(description="长期底仓 · 可执行宇宙版")
    ap.add_argument("--min-years", type=float, default=8.0, help="最少历史年数")
    ap.add_argument("--min-cover", type=float, default=0.9, help="窗口内最低覆盖度")
    ap.add_argument("--years", type=float, default=15.0,
                    help="组合窗口年数 (0=全历史); 避免后用'最早资产'当窗口")
    ap.add_argument("--sma", type=int, default=10)
    ap.add_argument("--sub", default="raw10y",
                    help="分片子目录 (默认 raw10y=近10年日线复权; raw 未复权已作废)")
    args = ap.parse_args()

    # 优先读分片 (抓取中断时也能分析); 否则读汇总
    RAW = CSV.parent / args.sub
    parts = []
    if RAW.exists():
        for p in sorted(RAW.glob("*.csv")):
            try:
                parts.append(pd.read_csv(p, parse_dates=["date"],
                                         usecols=["date", "close", "hl_symbol", "yahoo"]))
            except Exception:
                continue
    if parts:
        df = pd.concat(parts, ignore_index=True)
        src = f"{RAW.name}/ ({len(parts)} 分片)"
    elif CSV.exists():
        df = pd.read_csv(CSV, parse_dates=["date"],
                         usecols=["date", "close", "hl_symbol", "yahoo"])
        src = CSV.name
    else:
        print(f"缓存不存在: {CSV} 或 {RAW}\n先跑 sleeve_universe_fetch.py --fetch")
        return 1
    wide = df.pivot_table(index="date", columns="yahoo", values="close").sort_index()
    m_all = wide.resample("ME").last()
    m_win = m_all if args.years <= 0 else m_all.loc[
        m_all.index >= (m_all.index[-1] - pd.DateOffset(years=args.years))]
    span = (m_win.index[-1] - m_win.index[0]).days / 365.25

    # 在**分析窗口内**做覆盖度 + 历史长度过滤 (避免用"最早资产"当窗口)
    cov = m_win.notna().mean()
    keep = list(cov[cov >= args.min_cover].index)
    yrs = (m_win[keep].notna().sum() / 12.0)
    keep = [c for c in keep if yrs[c] >= args.min_years]
    M = m_win[keep]
    mret = M.pct_change()
    M = M.loc[:, mret.notna().sum() >= 24]
    mret = M.pct_change()

    print("=" * 100)
    print("凛冬堡 · 长期底仓 —— 可执行宇宙版 (HL 上真能交易的那些)")
    print("=" * 100)
    print(f"  数据源: {src} | 原始列 {wide.shape[1]} | 合格标的 ({args.years:.0f}年窗口) "
          f"**{M.shape[1]}** | 窗口 {M.index[0].date()} → {M.index[-1].date()} "
          f"({span:.1f} 年)")
    print(f"  全历史可用: 最长 {(m_all.notna().sum() / 12).max():.0f} 年 | 分片口径: {args.sub}"
          + ("（日线 · 复权 adjclose）" if args.sub.endswith("10y")
             else "（⚠️ 未复权/降采样, 结论不可用）"))

    # ---- 【0】数据质量体检 (复权 / 粒度 / 交易时段口径) ----
    dr = wide.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
    bars = wide.notna().sum()
    span_d = (wide.index[-1] - wide.index[0]).days / 365.25
    per_yr = len(wide) / max(span_d, 1e-9)
    print("\n" + "=" * 100)
    print("【0】数据质量体检")
    print("=" * 100)
    print(f"  粒度: {len(wide)} 根 / {span_d:.1f} 年 = **{per_yr:.0f} 根/年** → "
          + ("✅ **仅开盘 (session)**" if per_yr < 300
             else "7x24 (加密作息)"))
    print(f"  年化因子: √251  (若误用 √365 → Sharpe 虚高 {(365 / 251) ** 0.5 - 1:+.1%})")
    print(f"  复权: close=拆股+分红复权 / raw_close=仅拆股 "
          f"(未复权口径已隔离至 _deprecated/)")
    n30 = int((dr.abs() > 0.30).sum().sum())
    n50 = int((dr.abs() > 0.50).sum().sum())
    n15 = int((dr.abs() > 0.15).sum().sum())
    print(f"  离群跳变 |单日|: >15% {n15} 次 | >30% {n30} 次 | >50% {n50} 次 "
          f"(共 {int(dr.notna().sum().sum())} 个观测)")
    mx = dr.abs().max().sort_values(ascending=False)
    print(f"  最大单日 Top5: " + ", ".join(f"{k}:{v:+.0%}" for k, v in mx.head(5).items()))
    print(f"  K线数: min {bars.min()} / 中位 {int(bars.median())} / max {bars.max()} "
          f"→ {'✅ 长度齐整' if bars.max() - bars.min() < 60 else '⚠️ 长度不齐'}")
    print("=" * 100)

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
        if sma == -1:                            # 买入持有: 建仓后不再平衡
            x = m_all if cols is None else m_all[cols]
            norm = x.div(x.apply(lambda s: s.loc[s.first_valid_index()]))
            nav = norm.mean(axis=1)              # 等权建仓 → 权重随行漂移 = 真买入持有
            r = nav.pct_change().dropna()
            st = perf(r)
            n_act = float(x.notna().any().sum())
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

    # ---- 【4】全历史单标的长期趋势 ----
    print("\n" + "=" * 100)
    print("【4】全历史单标的长期趋势（每个资产用它自己的完整历史）")
    print("=" * 100)
    mf = m_all.pct_change(fill_method=None)
    recs = []
    for c in m_all.columns:
        a = perf(mf[c])
        if not a or a["n"] < 36:
            continue
        # 趋势过滤直接用**价格**与其均线 (NAV ∝ 价格 → 等价), 不构造净值曲线
        px = m_all[c]
        act = ((px > px.rolling(args.sma).mean()).shift(1).fillna(False)
               & mf[c].notna())
        b = perf(mf[c].where(act).fillna(0.0))
        recs.append((c, a, b))
    recs.sort(key=lambda r: -r[1]["n"])
    print(f"  {'资产':<12}{'类别':<6}{'年数':>6}{'年化':>10}{'波动':>9}{'Sharpe':>8}{'MDD':>9}"
          f"  |{'过滤后MDD':>11}{'过滤后Sh':>10}")
    print("  " + "-" * 96)
    for c, a, b in recs[:40]:
        print(f"  {c:<12}{asset_class(c):<6}{a['n'] / 12:>6.1f}{a['cagr']:>+10.1%}"
              f"{a['vol']:>9.1%}{a['sharpe']:>8.2f}{a['mdd']:>+9.1%}  |"
              f"{(b['mdd'] if b else float('nan')):>+11.1%}"
              f"{(b['sharpe'] if b else float('nan')):>10.2f}")
    if len(recs) > 40:
        print(f"  ... 其余 {len(recs) - 40} 个")

    # 过滤是否改善 MDD / Sharpe 的胜率统计 (长历史裁决)
    imp_mdd = sum(1 for _, a, b in recs if b and b["mdd"] > a["mdd"])
    imp_sh = sum(1 for _, a, b in recs if b and b["sharpe"] > a["sharpe"])
    n_ok = sum(1 for _, _, b in recs if b)
    print("\n" + "=" * 100)
    print(f"  ⭐ 趋势过滤在长历史上的裁决 (n={n_ok}): "
          f"MDD 改善 {imp_mdd}/{n_ok} ({imp_mdd / max(n_ok, 1):.0%}) | "
          f"Sharpe 改善 {imp_sh}/{n_ok} ({imp_sh / max(n_ok, 1):.0%})")
    print("     对比: 4.8 年样本上曾得出「MDD 腰斩」→ 长历史是否复现, 见上。")
    print("=" * 100)

    # ---- 【5】日线级体检 (真 MDD / √251 年化) ----
    print("\n" + "=" * 100)
    print("【5】日线级体检 —— 月线 MDD 系统性低估, 这里用**日频净值**算真回撤")
    print("=" * 100)
    dret = dr.clip(-0.5, 0.5)          # 单日 ±50% 以上 → 截断 (winsorize)
    print(f"  {'变体':<30}{'年化':>9}{'波动':>9}{'Sharpe':>8}{'真MDD':>9}{'空仓日':>8}{'持仓':>7}")
    print("  " + "-" * 86)
    daily_rows = {}
    _vv = [("全宇宙 · 无过滤", None, 0),
           (f"全宇宙 · {args.sma}月线过滤", None, args.sma),
           ("全宇宙 · 12月线过滤", None, 12)]
    if core_cols:
        _vv += [(f"核心资产({len(core_cols)}) · 无过滤 ⭐事前可执行", core_cols, 0),
                (f"核心资产({len(core_cols)}) · 12月线过滤", core_cols, 12)]
    for label, cols, sma in _vv:
        X = M if cols is None else M[cols]
        if sma and sma > 0:
            m_act = ((X > X.rolling(sma).mean()).shift(1) & X.notna())
        else:
            m_act = pd.DataFrame(True, index=X.index, columns=X.columns)
        r, sel = daily_nav(dret, m_act)
        st = daily_perf(r)
        if not st:
            continue
        daily_rows[label] = st
        cash = float((sel.sum(axis=1) == 0).mean())
        npos = float(sel.sum(axis=1).mean())
        print(f"  {label:<30}{st['cagr']:>+8.1%}{st['vol']:>9.1%}{st['sharpe']:>8.2f}"
              f"{st['mdd']:>+9.1%}{cash:>8.1%}{npos:>7.1f}")
    m0 = rows.get("全宇宙 · 无过滤")
    d0 = daily_rows.get("全宇宙 · 无过滤")
    if m0 and d0:
        print(f"\n  月线 vs 日线 MDD 差: {m0['mdd']:+.1%} → {d0['mdd']:+.1%} "
              f"(低估 {abs(d0['mdd']) - abs(m0['mdd']):.1%})")
    print("  读法: 用这列的 **真 MDD** 做风险定档, 月线那列只用于横向比较。")
    print("=" * 100)
    return 0


if __name__ == "__main__":
    sys.exit(main())
