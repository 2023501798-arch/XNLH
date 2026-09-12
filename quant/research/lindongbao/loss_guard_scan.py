#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 减损防线扫描 (loss_guard_scan)
=========================================
**方向**: 不找 alpha, 只减少亏损 (项目路线图 T-18 精神)

**目标**: 找出「现役 `dual_mode_1h` 容易亏钱」的**可前视前置条件** ——
落在该条件内时减仓/停手, 提升 Sharpe / 降低 MDD。

**与 BREADTH_GATE 的分工**: 它管极端危机(见顶急坠停手), 本扫描管**日常磨损**。

三重铁律 (上轮踩坑后的自我约束):
  1. **严格可前视**: 所有特征 `shift(1)`, 只用 T−1 收盘前的信息
  2. **限制假设数量**: 只测有机制依据的少数特征, 不做暴力搜索
  3. **多重检验校正**: 报告 Bonferroni 阈值 + OOS 分段双保险

特征族 (机制依据):
    B 广度类 : 昨日 B / B 的 7 日变化       → 广度见顶 = 系统性风险
    V 波动类 : 昨日市场振幅 / 5 日波动率    → 高波动 = 假信号多
    T 趋势类 : 昨日涨跌 / 3 日累计          → 动量 vs 反转环境
    D 分散类 : 截面收益标准差               → 个股分化 = 选股风险
    S 内部类 : 昨日现役信号笔数             → 拥挤度

用法:
  python quant/research/lindongbao/loss_guard_scan.py
"""
import argparse
import importlib.util
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent      # quant/research/lindongbao
_RESEARCH = _HERE.parent                     # quant/research
_QUANT_DIR = _RESEARCH.parent                # quant
for _p in [str(_QUANT_DIR), str(_RESEARCH), str(_HERE)]:
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

from factor_lab import find_available_db, load_universe_data   # noqa: E402
from regime_profiler import load_symbols                        # noqa: E402
from standby_eval import incumb_trades                          # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def load_breadth_series(breadth_db):
    """复用 check_breadth.load_breadth 拿 B 序列 (全宇宙站上20日线占比)"""
    spec = importlib.util.spec_from_file_location(
        "cb", str(_QUANT_DIR / "scripts" / "check_breadth.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    b, _ref, _, _ = mod.load_breadth(str(breadth_db))
    return b


def build_features(data, breadth_db, min_bars_day=6):
    """构造 T 日市场特征 (稍后统一 shift(1) 变成可前视)"""
    disp_cols, amp_cols, nsig_cols = {}, {}, {}
    for sym, df in data.items():
        d = df.copy()
        d["dt"] = pd.to_datetime(d["ts"])
        d = d[d["dt"].dt.dayofweek < 5].sort_values("dt")
        d["date"] = d["dt"].dt.date
        g = d.groupby("date")
        day = pd.DataFrame({
            "open": g["open"].first(), "close": g["close"].last(),
            "high": g["high"].max(), "low": g["low"].min(),
            "n": g["close"].size(),
        })
        day = day[day["n"] >= min_bars_day]
        day["disp"] = (day["close"] - day["open"]) / (day["open"] + 1e-12)
        day["amp"] = (day["high"] - day["low"]) / (day["open"] + 1e-12)
        day.index = pd.to_datetime(day.index)
        disp_cols[sym] = day["disp"]
        amp_cols[sym] = day["amp"]

    p_disp = pd.DataFrame(disp_cols)
    p_amp = pd.DataFrame(amp_cols)

    f = pd.DataFrame(index=p_disp.index)
    f["mkt_ret"] = p_disp.mean(axis=1)
    f["mkt_amp"] = p_amp.mean(axis=1)
    f["xsec_std"] = p_disp.std(axis=1)
    f["vol5"] = f["mkt_ret"].rolling(5).std()
    f["ret3"] = f["mkt_ret"].rolling(3).sum()

    # 广度 (样本更短, 单独 join)
    try:
        b = load_breadth_series(breadth_db)
        b.index = pd.to_datetime(b.index)
        f["B"] = b.reindex(f.index)
        f["B_chg7"] = f["B"].diff(7)
    except Exception as e:
        print(f"  ⚠ 广度序列加载失败 ({e}), B 系列特征跳过")
    return f


def tstat(ser):
    n = len(ser)
    if n < 3:
        return float("nan")
    return float(ser.mean() / (ser.std(ddof=1) / np.sqrt(n) + 1e-12))


def main():
    ap = argparse.ArgumentParser(description="现役减损防线扫描")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--breadth-db", default=str(_QUANT_DIR / "data" / "alpha_os.db"))
    ap.add_argument("--hold", type=int, default=3)
    ap.add_argument("--min-bars", type=int, default=2000)
    ap.add_argument("--quantiles", type=int, default=3)
    args = ap.parse_args()

    db_path = find_available_db(args.db)
    print("=" * 100)
    print("凛冬堡 · 减损防线扫描 (不找 alpha, 只减少亏损)")
    print("=" * 100)
    print(f"  数据源: {db_path}")

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, args.min_bars)
    finally:
        conn.close()
    data = load_universe_data(db_path, syms)
    print(f"  标的 {len(data)} 只")

    # 现役逐日收益 (假设交易口径: 不过滤 Gate, 用于识别"什么条件下会亏")
    it = incumb_trades(data, args.hold)
    it["date"] = pd.to_datetime(it["date"])
    inc = it.groupby("date")["ret"].mean() * 1e4
    print(f"  现役逐日收益: {len(inc)} 天 | 日均 {inc.mean():+.2f} bp | "
          f"胜率 {(inc > 0).mean():.1%} | 亏损日 {int((inc < 0).sum())} 天")

    feat = build_features(data, args.breadth_db)

    # ★ 全部 shift(1): 用 T−1 收盘可得信息预测 T 日
    fprev = feat.shift(1)
    common = fprev.index.intersection(inc.index)
    X = fprev.loc[common]
    y = inc.loc[common]
    print(f"  对齐样本: {len(common)} 天 "
          f"({common.min().date()} ~ {common.max().date()})")

    check_cols = [c for c in ["B", "B_chg7", "mkt_amp", "vol5", "mkt_ret",
                              "ret3", "xsec_std"] if c in X.columns]
    n_tests = len(check_cols) * args.quantiles
    t_bonf = 3.0 if n_tests > 15 else 2.5
    print(f"\n  特征数 {len(check_cols)} × 分层 {args.quantiles} = "
          f"{n_tests} 个检验")
    print(f"  Bonferroni 参考阈值: |t| > {t_bonf:.1f} (n={n_tests} 次检验)")

    print("\n" + "=" * 100)
    print("【1】单特征分层: 现役日收益 (按 T−1 特征三分位)")
    print("=" * 100)
    print(f"  {'特征 (T−1)':<14} {'层':<4} {'天数':>5} {'日均bp':>9} {'胜率':>7} "
          f"{'t值':>7} {'中位bp':>9}  判定")
    print("  " + "-" * 90)

    flags = []
    for col in check_cols:
        s = X[col]
        valid = s.notna()
        if valid.sum() < 30:
            print(f"  {col:<14} {'—':<4} {valid.sum():>5}   样本不足")
            continue
        try:
            q = pd.qcut(s[valid], args.quantiles, labels=False, duplicates="drop")
        except Exception:
            continue
        labels = {0: "低", 1: "中", 2: "高"} if args.quantiles == 3 else {}
        for lv in sorted(q.unique()):
            idx = q[q == lv].index
            sub = y.reindex(idx).dropna()
            if len(sub) < 5:
                continue
            t = tstat(sub)
            mark = ""
            if t < -t_bonf:
                mark = "🔴 显著亏损(过Bonf)"
            elif t > t_bonf:
                mark = "🟢 显著盈利(过Bonf)"
            elif t < -2.0:
                mark = "⚠ 弱负"
            elif t > 2.0:
                mark = "💡 弱正"
            if abs(t) > 2.0:
                flags.append((col, labels.get(lv, str(lv)), len(sub), sub.mean(), t))
            print(f"  {col:<14} {labels.get(lv, str(lv)):<4} {len(sub):>5} "
                  f"{sub.mean():>+9.2f} {(sub > 0).mean():>6.1%} {t:>7.2f} "
                  f"{sub.median():>+9.2f}  {mark}")

    print("\n" + "=" * 100)
    print("【2】|t|>2 的候选层 + OOS 分段验证 (负=减损候选 / 正=加仓候选)")
    print("=" * 100)
    if not flags:
        print("  ❌ 无任何特征层达到 |t|>2 → 未找到可用的前置条件")
    else:
        cut = int(len(common) * 0.7)
        s1, s2 = common[:cut], common[cut:]
        print(f"  {'特征':<14} {'层':<4} {'全样本':>18} {'训练段(70%)':>16} {'OOS段(30%)':>16}")
        print("  " + "-" * 80)
        for col, lv, n_, m_, t_ in flags:
            s = X[col]
            valid = s.notna()
            q = pd.qcut(s[valid], args.quantiles, labels=False, duplicates="drop")
            lvmap = {"低": 0, "中": 1, "高": 2}
            idx = q[q == lvmap.get(lv, 0)].index
            seg1 = y.reindex(idx.intersection(s1)).dropna()
            seg2 = y.reindex(idx.intersection(s2)).dropna()
            f1 = f"{seg1.mean():+.2f}bp n={len(seg1)}" if len(seg1) else "—"
            f2 = f"{seg2.mean():+.2f}bp n={len(seg2)}" if len(seg2) else "—"
            if len(seg1) >= 3 and len(seg2) >= 3:
                if seg1.mean() < 0 and seg2.mean() < 0:
                    ok = "✅ 双段为负 (减损候选)"
                elif seg1.mean() > 0 and seg2.mean() > 0:
                    ok = "✅ 双段为正 (加仓候选)"
                else:
                    ok = "⚠ 段间不一致 (丢弃)"
            else:
                ok = "⚠ 分段样本不足"
            print(f"  {col:<14} {lv:<4} {m_:>+9.2f}bp t={t_:>5.2f}  "
                  f"{f1:>16} {f2:>16}  {ok}")

    print("\n" + "=" * 100)
    print("判读")
    print("=" * 100)
    print("  🔴 显著亏损(过Bonf) / ⚠ 弱负 / 💡 弱正 / 🟢 显著盈利(过Bonf)")
    print("  减损门槛需: (a) 全样本显著为负 (b) OOS 两段均为负 (c) 机制可解释")
    print("  加仓门槛需: (a) 全样本显著为正 (b) OOS 两段均为正 (c) 机制可解释")
    print("  若两侧均为空 → 现役的日间波动不可由 T−1 市场特征前瞻区分")
    return 0


if __name__ == "__main__":
    sys.exit(main())
