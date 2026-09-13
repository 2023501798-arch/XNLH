#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gate_fill_study.py — Gate ON 替换因子填空研究 (用户裁定方向)
=============================================================
用户想法: 面包度门禁拦截 (Gate ON) 时主因子不工作, 找一个替换因子上场。

本脚本定量回答:
  Q1 Gate ON 的日子里, 各候选因子能赚多少? (对比现状: 生产在 ON 日 = 0)
  Q2 优势是否只在单一事件段? (Gate ON 日按连续段拆集, 逐集稳健性)
  Q3 全期切换回测: ON→替换因子 / OFF→现役 vs 现状 (ON→空仓), 增量多少?
  Q4 急坠日稳健性 (Gate ON 日样本少, 用急坠日做超集对照)

关键机制事实: 面包度门禁是周二 12:00 UTC 周频判定、状态写入 shadow_state 由引擎
实时读取 —— 门禁状态在交易时点已知, ON→替换 的切换**无前视问题**, 可直接实现。
(与 regime 标签的事后性不同; 但日级标签在周二判定当日内有半天级模糊, 注明)

口径:
  - 行情: quant/data/hyperliquid_1h.db (61 只, 截止 2026-09-06 15:00 UTC, mode=ro)
  - 面包度: quant/data/alpha_os.db 生产同源状态机 (坑: 不能用 HL 库算, standby/README 坑 1)
  - 现役: build_dual_mode_opening_signal 物理同源, 每日每标的首次信号, 持有 3 bar
  - 替换因子: 截面 rank Top/Bottom 20% 各最多 5 标的, 次 bar 开盘入场, 持有 3 bar
  - 费率: A=Tier0 (0.9+0.3bp) / B=保守 (4.5+1.5bp), 双口径
  - 候选: 反转族 6 个 (09-11 regime 扫描核心) + rel_strength_24 / vol_trend_12
    (本轮 vol_tilt_study 唯二通过 真伪检验+OOS 的幸存者)
  - 研究边界: 只读沙盒; 填空机制接入生产需走四道门禁+用户拍板, 本报告仅为证据
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent            # quant/research/lindongbao
_RESEARCH = _HERE.parent                           # quant/research (公共层)
_QUANT_DIR = _HERE.parents[1]                      # quant
_ROOT = _HERE.parents[2]                           # 工作区根
for p in (str(_ROOT), str(_QUANT_DIR), str(_RESEARCH), str(_HERE)):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from vol_tilt_study import (portfolio_daily, metrics, incumbent_trades,
                            FEE_A, FEE_B, MIN_BARS)
from quant.research.factor_lab import load_universe_data
from quant.research.regime_profiler import load_symbols, load_breadth_state
from regime_factor_lab import build_regime_frame, CUSTOM  # 同目录 (2026-09-13 迁移后)
from factor_miner import FACTOR_REGISTRY                  # 同目录 (2026-09-13 迁移后)

DB = _QUANT_DIR / "data" / "hyperliquid_1h.db"
BREADTH_DB = _QUANT_DIR / "data" / "alpha_os.db"
REPORT = _HERE / "GATE_FILL_STUDY_20260912.md"

CANDIDATES = ["ema_dist_24_rev", "ret_z_24", "range_pos_24", "rsi_14",
              "reversal_12h", "vol_breakout_20", "rel_strength_24", "vol_trend_12"]


def factor_series(name, sym, df):
    if name in CUSTOM:
        return CUSTOM[name](df)
    if name in FACTOR_REGISTRY:
        func, param = FACTOR_REGISTRY[name]
        return func(df, param) if param is not None else func(df)
    from quant.research.factor_lab import extract_factor_series
    return extract_factor_series(name, sym, df)


def build_panel(name, data, hold=3):
    rows = []
    for sym, df in data.items():
        try:
            f = factor_series(name, sym, df)
        except Exception:
            continue
        if f is None or f.isna().all():
            continue
        fwd = df["close"].shift(-hold) / df["close"] - 1.0
        rows.append(pd.DataFrame({
            "ts": pd.to_datetime(df["ts"]), "symbol": sym,
            "factor": f.values, "fwd": fwd.values}))
    if not rows:
        return pd.DataFrame()
    p = pd.concat(rows, ignore_index=True).dropna(subset=["factor"])
    p = p[p["ts"].dt.dayofweek < 5]
    return p


def ic_sign(panel):
    """全样本截面 IC 符号 (评估口径, 与 09-11 管线一致)"""
    ics = []
    for _, g in panel.groupby("ts"):
        gg = g.dropna(subset=["fwd"])
        if len(gg) < 5:
            continue
        ic = gg["factor"].corr(gg["fwd"], method="spearman")
        if np.isfinite(ic):
            ics.append(ic)
    return 1.0 if (not ics or np.mean(ics) > 0) else -1.0


def episodes(on_dates, max_gap_days=3):
    """连续 Gate ON 日拆集 (间隔 <= max_gap 归同集)"""
    if not on_dates:
        return []
    ds = sorted(pd.Timestamp(d) for d in on_dates)
    eps, cur = [], [ds[0]]
    for d in ds[1:]:
        if (d - cur[-1]).days <= max_gap_days:
            cur.append(d)
        else:
            eps.append(cur)
            cur = [d]
    eps.append(cur)
    return eps


def main():
    import sqlite3
    print("🔬 gate_fill_study — Gate ON 替换因子填空研究")
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, MIN_BARS)
    finally:
        conn.close()
    data = load_universe_data(DB, syms)
    last_ts = max(pd.to_datetime(df["ts"]).max() for df in data.values())
    print(f"  标的 {len(data)} 只 | 行情截止 {last_ts} UTC (mode=ro)")

    regime_df = build_regime_frame(DB, MIN_BARS)
    gate_df, _ = load_breadth_state(str(BREADTH_DB), list(regime_df.index))
    gate_map = dict(zip(pd.to_datetime(gate_df["date"]).dt.date, gate_df["gate"]))
    regime_by_date = {d.date(): r for d, r in regime_df["regime"].items()}
    on_dates = sorted(d for d, g in gate_map.items() if g == "ON")
    all_days = sorted(gate_map.keys())
    print(f"  面包度源: alpha_os.db (生产同源) | 工作日 {len(all_days)} 天 | "
          f"Gate ON {len(on_dates)} 天")
    eps = episodes(on_dates)
    print(f"  Gate ON 连续段 {len(eps)} 个:")
    for i, ep in enumerate(eps, 1):
        print(f"    段{i}: {ep[0].date()} ~ {ep[-1].date()} ({len(ep)} 天)")

    # 现役 (物理同源)
    inc = incumbent_trades(data)
    inc["date"] = pd.to_datetime(inc["date"]).dt.date
    inc_daily = inc.groupby("date")["ret"].mean()

    rows = []
    daily_all = {}
    for name in CANDIDATES:
        p = build_panel(name, data)
        if p.empty:
            continue
        sign = ic_sign(p)
        trades, _ = portfolio_daily(p, data, sign, "LS")
        if trades.empty:
            continue
        trades["date"] = pd.to_datetime(trades["date"]).dt.date
        daily = trades.groupby("date")["ret"].mean()
        daily_all[name] = daily
        for fee_label, fee in (("A", FEE_A), ("B", FEE_B)):
            daily_fee = daily - sum(fee) / 1e4
            on_days = [d for d in daily_fee.index if gate_map.get(d) == "ON"]
            on_days_inc = [d for d in inc_daily.index if gate_map.get(d) == "ON"]
            rec = {"factor": name, "fee": fee_label, "sign": sign,
                   "n_on": len(on_days),
                   "on_mean_bp": daily_fee.reindex(on_days).mean() * 1e4 if on_days else np.nan,
                   "on_wr": (daily_fee.reindex(on_days) > 0).mean() if on_days else np.nan,
                   "on_cum": float((1 + daily_fee.reindex(on_days).fillna(0)).prod() - 1) if on_days else np.nan,
                   "inc_on_mean_bp": inc_daily.reindex(on_days_inc).mean() * 1e4 if on_days_inc else np.nan,
                   }
            # 逐集
            for i, ep in enumerate(eps, 1):
                ep_set = set(d.date() for d in ep)
                ep_days = [d for d in on_days if d in ep_set]
                rec[f"ep{i}_mean_bp"] = daily_fee.reindex(ep_days).mean() * 1e4 if ep_days else np.nan
            # 急坠日
            crash_days = [d for d in daily_fee.index if regime_by_date.get(d) == "单边急跌"]
            rec["crash_mean_bp"] = daily_fee.reindex(crash_days).mean() * 1e4 if crash_days else np.nan
            # 全期切换 (fee A 口径在循环里也各算一份)
            sw, base = [], []
            for d in all_days:
                b = daily_fee.get(d, 0.0)
                ic_ = inc_daily.get(d, 0.0)
                if gate_map.get(d) == "ON":
                    sw.append(b)
                    base.append(0.0)
                else:
                    sw.append(ic_)
                    base.append(ic_)
            sw_s, base_s = pd.Series(sw), pd.Series(base)
            m_base = metrics(base_s, periods_per_year=252)
            m_sw = metrics(sw_s, periods_per_year=252)
            rec["base_cum"] = m_base["cum"] if m_base else np.nan
            rec["sw_cum"] = m_sw["cum"] if m_sw else np.nan
            rec["base_sharpe"] = m_base["sharpe"] if m_base else np.nan
            rec["sw_sharpe"] = m_sw["sharpe"] if m_sw else np.nan
            rec["delta_pp"] = (m_sw["cum"] - m_base["cum"]) * 100 if (m_sw and m_base) else np.nan
            rows.append(rec)
    rdf = pd.DataFrame(rows)

    # ── Q1: Gate ON 填空能力 ──
    print("\n" + "=" * 108)
    print("【Q1】Gate ON 日填空能力 (次bar开盘入场, 净bp/日; 现状 = ON 日空仓 0)")
    print("=" * 108)
    print(f"  {'因子':<18} {'费':<2} {'ON日':>4} {'ON日均':>9} {'胜率':>6} {'ON累计':>8} "
          f"{'现役若交易':>10} {'急坠日均':>9}")
    for _, r in rdf[rdf["fee"] == "A"].iterrows():
        print(f"  {r['factor']:<18} {r['fee']:<2} {r['n_on']:>4.0f} {r['on_mean_bp']:>+9.1f} "
              f"{r['on_wr']:>6.1%} {r['on_cum']:>+8.2%} {r['inc_on_mean_bp']:>+10.1f} "
              f"{r['crash_mean_bp']:>+9.1f}")

    # ── Q2: 分集稳健性 ──
    print("\n" + "=" * 108)
    print("【Q2】Gate ON 连续段拆集 (费率 A, 段日均bp — 检验优势是否依赖单一事件)")
    print("=" * 108)
    hdr = f"  {'因子':<18} " + " ".join(f"{'段' + str(i):>10}" for i in range(1, len(eps) + 1))
    print(hdr)
    for _, r in rdf[rdf["fee"] == "A"].iterrows():
        cells = " ".join(f"{r.get(f'ep{i}_mean_bp', np.nan):>+10.1f}" for i in range(1, len(eps) + 1))
        print(f"  {r['factor']:<18} {cells}")

    # ── Q3: 全期切换回测 ──
    print("\n" + "=" * 108)
    print("【Q3】全期切换回测: Gate ON→替换因子 / OFF→现役  vs  现状 (ON→空仓)  [费率 A]")
    print("=" * 108)
    print(f"  {'因子':<18} {'现状累计':>9} {'切换累计':>9} {'增量pp':>8} "
          f"{'现状Sharpe':>10} {'切换Sharpe':>10}")
    for _, r in rdf[rdf["fee"] == "A"].iterrows():
        print(f"  {r['factor']:<18} {r['base_cum']:>+9.2%} {r['sw_cum']:>+9.2%} "
              f"{r['delta_pp']:>+8.2f} {r['base_sharpe']:>10.2f} {r['sw_sharpe']:>10.2f}")

    # ── 费率 B 对照 ──
    print("\n" + "=" * 108)
    print("【费率 B 对照】保守费率 (4.5+1.5bp) 下的 ON 日均与切换增量")
    print("=" * 108)
    print(f"  {'因子':<18} {'ON日均':>9} {'切换增量pp':>10}")
    for _, r in rdf[rdf["fee"] == "B"].iterrows():
        print(f"  {r['factor']:<18} {r['on_mean_bp']:>+9.1f} {r['delta_pp']:>+10.2f}")

    # ── 报告 ──
    lines = [
        "# XNLH Gate ON 替换因子填空研究报告 (用户裁定方向)", "",
        "- **想法**: 面包度门禁拦截 (Gate ON) 时主因子停手, 由替换因子顶上",
        "- **脚本**: `quant/research/gate_fill_study.py` | **命令**: `python quant/research/gate_fill_study.py`",
        "- **行情**: hyperliquid_1h.db (61 只, 截止 2026-09-06 15:00 UTC, mode=ro)",
        "- **面包度**: alpha_os.db 生产同源状态机 (不能用 HL 库算, standby/README 坑 1)",
        "- **关键机制事实**: 门禁为周二 12:00 UTC 周频判定、引擎实时读取 → ON→替换切换无前视, 可实现",
        "- **入场**: 次 bar 开盘 (无 close 偏差), 持有 3 bar; Top/Bottom 20% 各 5 标的双向",
        "- **费率**: A=Tier0 (0.9+0.3bp) / B=保守 (4.5+1.5bp)",
        "- **研究边界**: 只读沙盒证据; 接入生产需四道门禁 + 用户拍板, 与凛冬堡 standby/ 线互证", "",
        "## Q1 Gate ON 日填空能力 (费率 A)", "",
        "| 因子 | ON日数 | ON日均bp | 胜率 | ON累计 | 现役若交易bp | 急坠日均bp |",
        "|:---|---:|---:|---:|---:|---:|---:|"]
    for _, r in rdf[rdf["fee"] == "A"].iterrows():
        lines.append(f"| {r['factor']} | {r['n_on']:.0f} | {r['on_mean_bp']:+.1f} | "
                     f"{r['on_wr']:.1%} | {r['on_cum']:+.2%} | {r['inc_on_mean_bp']:+.1f} | "
                     f"{r['crash_mean_bp']:+.1f} |")
    lines += ["", "## Q2 分集稳健性 (段日均bp, 费率 A)", "",
              "| 因子 | " + " | ".join(f"段{i} ({e[0].date()}~{e[-1].date()})" for i, e in enumerate(eps, 1)) + " |",
              "|:---|" + "---:|" * len(eps)]
    for _, r in rdf[rdf["fee"] == "A"].iterrows():
        lines.append(f"| {r['factor']} | " +
                     " | ".join(f"{r.get(f'ep{i}_mean_bp', np.nan):+.1f}" for i in range(1, len(eps) + 1)) + " |")
    lines += ["", "## Q3 全期切换回测 (费率 A)", "",
              "| 因子 | 现状累计 | 切换累计 | 增量pp | 现状Sharpe | 切换Sharpe |",
              "|:---|---:|---:|---:|---:|---:|"]
    for _, r in rdf[rdf["fee"] == "A"].iterrows():
        lines.append(f"| {r['factor']} | {r['base_cum']:+.2%} | {r['sw_cum']:+.2%} | "
                     f"{r['delta_pp']:+.2f} | {r['base_sharpe']:.2f} | {r['sw_sharpe']:.2f} |")
    lines += ["", "## 费率 B 对照", "",
              "| 因子 | ON日均bp | 切换增量pp |", "|:---|---:|---:|"]
    for _, r in rdf[rdf["fee"] == "B"].iterrows():
        lines.append(f"| {r['factor']} | {r['on_mean_bp']:+.1f} | {r['delta_pp']:+.2f} |")
    lines += ["", "## 口径与边界", "",
              "- Gate ON 日 = alpha_os 生产状态机判定的 ON 工作日; 现状 = 生产在 ON 日不交易 (贡献 0)。",
              "- 替换因子与现役同用次bar开盘入场; 反转族在全样本中间价真伪检验中曾不过关,",
              "  本评估的次bar开盘入场已剔除其主要偏差源 (close 极值入场), 属于更严格口径。",
              "- Gate ON 日样本少 (分集后 n 更小), 结论以方向性证据为度; 与凛冬堡 standby/ 线交叉验证。",
              "- 资金费、并发约束、5 标的等权未完全建模; 本报告不构成生产变更指令。", ""]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n📄 报告已导出: {REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
