#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gen3_evolution_study.py — Gen3 因子进化研究: 趋势加速度设计空间扫描 (ZCode 线)
==============================================================================
进化逻辑: Gen1 (09-11, 94 原始因子) → 中间价真伪筛 → Gen2 (rel_strength_24 =
24h−72h 差分动量, 本轮唯一过 真伪+OOS+全状态非负 三关的因子) →
Gen3 = 在差分动量设计空间做结构扫描, 全纪律管线筛选, 回答两个问题:

  Q1 有没有比 rel_strength_24 (24,72) 更强的下一代加速度因子?
  Q2 rel_strength_24 是不是该设计空间的局部最优? (窗口敏感性 / 归一化增益)

纪律管线 (每候选全过才算数, 与本轮已确立口径一致):
  Gate-A 真伪:   close→mid IC 保留率 >= 0.7 且 mid LS 净 > 0 (auth_scan 同源思路)
  Gate-B 符号:   结构性方向 (+1, 高加速度做多); 训练/OOS 双段 IC 同号且 OOS t>0
  Gate-C 状态:   regime x gate 全格 IC >= 0 (n>=30), 无急坠反号
  Gate-D 经济:   LS/TILT 次 bar 开盘入场, 费率 A/B 双口径, OOS 段不衰减
  Gate-E 填空:   Gate ON 日均 bp + 全期切换增量 (用户裁定的落地场景)
  Gate-F 冗余:   与 rel_strength_24 基线 / 现役 dual_mode 的日收益相关
                 (同族高相关 = 不是新因子, 只是同一信号的换窗)

数据: hyperliquid_1h.db (61 只 XYZ-, 截止 2026-09-06 15:00 UTC, mode=ro)
面包度: alpha_os.db 生产同源 | 研究边界: 只读沙盒, 不构成生产变更指令
"""
import sqlite3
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

from vol_tilt_study import (portfolio_daily, metrics, ic_by_ts, incumbent_trades,
                            FEE_A, FEE_B, MIN_BARS)
from quant.research.factor_lab import load_universe_data
from quant.research.regime_profiler import load_symbols, load_breadth_state
from regime_factor_lab import build_regime_frame, CUSTOM  # 同目录 (2026-09-13 迁移后)

DB = _QUANT_DIR / "data" / "hyperliquid_1h.db"
BREADTH_DB = _QUANT_DIR / "data" / "alpha_os.db"
REPORT = _HERE / "GEN3_EVOLUTION_STUDY_20260912.md"
BASELINE = ("accel_24_72", None)   # = rel_strength_24, 参照系


# ------------------------------------------------------------ 因子构造
def fs_accel(s, l):
    def f(df):
        return df["close"].pct_change(s) - df["close"].pct_change(l)
    return f


def fs_accel_z(s, l, win=168):
    def f(df):
        a = df["close"].pct_change(s) - df["close"].pct_change(l)
        return a / a.rolling(win, min_periods=50).std()
    return f


def fs_accel_atr(s, l, win=48):
    def f(df):
        a = df["close"].pct_change(s) - df["close"].pct_change(l)
        tr = pd.concat([df["high"] - df["low"],
                        (df["high"] - df["close"].shift()).abs(),
                        (df["low"] - df["close"].shift()).abs()], axis=1).max(axis=1)
        return a / (tr.rolling(win).mean() / df["close"] + 1e-12)
    return f


CANDIDATES = {}
for s, l in [(6, 12), (6, 24), (6, 48), (12, 24), (12, 48), (12, 96),
             (24, 72), (24, 120), (48, 144), (48, 192)]:
    CANDIDATES[f"accel_{s}_{l}"] = fs_accel(s, l)
CANDIDATES["accelz_12_48"] = fs_accel_z(12, 48)
CANDIDATES["accelz_24_72"] = fs_accel_z(24, 72)
CANDIDATES["accelatr_12_48"] = fs_accel_atr(12, 48)
CANDIDATES["accelatr_24_72"] = fs_accel_atr(24, 72)


def build_panel(builder, data, mid=False, hold=3):
    rows = []
    for sym, df in data.items():
        try:
            d2 = df
            if mid:
                d2 = df.copy()
                d2["close"] = (df["high"] + df["low"]) / 2.0
            f = builder(d2)
        except Exception:
            continue
        if f is None or f.isna().all():
            continue
        fwd = d2["close"].shift(-hold) / d2["close"] - 1.0
        rows.append(pd.DataFrame({
            "ts": pd.to_datetime(df["ts"]), "symbol": sym,
            "factor": f.values, "fwd": fwd.values}))
    if not rows:
        return pd.DataFrame()
    p = pd.concat(rows, ignore_index=True).dropna(subset=["factor"])
    p = p[p["ts"].dt.dayofweek < 5]
    return p


def combo_panel(p1, p2):
    """两因子截面 rank 标准化等权 (组合候选)"""
    a = p1[["ts", "symbol", "fwd"]].merge(
        p1[["ts", "symbol", "factor"]].rename(columns={"factor": "f1"}),
        on=["ts", "symbol"])
    b = p2[["ts", "symbol", "factor"]].rename(columns={"factor": "f2"})
    m = a.merge(b, on=["ts", "symbol"])
    m["factor"] = ((m["f1"].rank(pct=True) + m["f2"].rank(pct=True)) / 2.0)
    return m[["ts", "symbol", "factor", "fwd"]]


def cheap_ls_net(panel, sign=1.0, cost_bp=3.0):
    """廉价 LS 净: 每 ts Top20% 均值 − Bottom20% 均值, 平价成本 (筛选用)"""
    p = panel.copy()
    p["rk"] = p.groupby("ts")["factor"].rank(pct=True)
    g = p.dropna(subset=["fwd"]).groupby("ts")
    out = []
    for _, gg in g:
        top = gg[gg["rk"] >= 0.8]["fwd"].mean()
        bot = gg[gg["rk"] <= 0.2]["fwd"].mean()
        if np.isfinite(top) and np.isfinite(bot):
            out.append((top - bot) * sign - cost_bp / 1e4)
    return float(np.mean(out)) * 1e4 if out else np.nan


def regime_min_cell(ic, regime_by_date, gate_map):
    df = pd.DataFrame({"ts": ic.index})
    df["date"] = df["ts"].dt.date
    df["rg"] = df["date"].map(regime_by_date)
    df["gt"] = df["date"].map(gate_map)
    df["ic"] = ic.values
    mins = []
    for (rg, gt), g in df.dropna(subset=["rg"]).groupby(["rg", "gt"]):
        if len(g) >= 30:
            m = float(g["ic"].mean())
            t = float(m / (g["ic"].std(ddof=1) / np.sqrt(len(g)) + 1e-12))
            mins.append((m, len(g), f"{rg}/{gt}", t))
    if not mins:
        return np.nan, 0, "无有效格", np.nan
    worst = min(mins, key=lambda x: x[0])
    return worst[0], worst[1], worst[2], worst[3]


# ------------------------------------------------------------ main
def main():
    print("🧬 gen3_evolution_study — 趋势加速度设计空间扫描 (Gen3)")
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, MIN_BARS)
    finally:
        conn.close()
    data = load_universe_data(DB, syms)
    last_ts = max(pd.to_datetime(df["ts"]).max() for df in data.values())
    print(f"  标的 {len(data)} 只 | 截止 {last_ts} UTC (mode=ro)")

    regime_df = build_regime_frame(DB, MIN_BARS)
    regime_by_date = {d.date(): r for d, r in regime_df["regime"].items()}
    gate_df, _ = load_breadth_state(str(BREADTH_DB), list(regime_df.index))
    gate_map = dict(zip(pd.to_datetime(gate_df["date"]).dt.date, gate_df["gate"]))
    on_dates = sorted(d for d, g in gate_map.items() if g == "ON")

    # 基线组合候选需要 rel_strength_24 与 range_pos_24 面板
    rs_panel = build_panel(CUSTOM["rel_strength_24"], data) if "rel_strength_24" in CUSTOM \
        else build_panel(fs_accel(24, 72), data)
    rp_panel = build_panel(CUSTOM["range_pos_24"], data) if "range_pos_24" in CUSTOM else None

    inc = incumbent_trades(data)
    inc["date"] = pd.to_datetime(inc["date"]).dt.date
    inc_daily = inc.groupby("date")["ret"].mean()

    stageA, panels_close = [], {}
    for name, builder in CANDIDATES.items():
        pc = build_panel(builder, data)
        if pc.empty:
            continue
        panels_close[name] = pc
        pm = build_panel(builder, data, mid=True)
        ic_c = ic_by_ts(pc)
        ic_m = ic_by_ts(pm)
        cut = ic_c.index[int(len(ic_c) * 0.7)]
        ic_tr, ic_oo = ic_c[ic_c.index < cut], ic_c[ic_c.index >= cut]
        ret = float(ic_m.mean() / ic_c.mean()) if ic_c.mean() != 0 else np.nan
        mid_ls = cheap_ls_net(pm)
        mn, mn_n, mn_cell, mn_t = regime_min_cell(ic_c, regime_by_date, gate_map)
        stageA.append({
            "name": name, "ic": float(ic_c.mean()),
            "t_oo": float(ic_oo.mean() / (ic_oo.std(ddof=1) / np.sqrt(len(ic_oo)) + 1e-12)),
            "ic_tr": float(ic_tr.mean()), "ic_oo": float(ic_oo.mean()),
            "retention": ret, "mid_ls": mid_ls,
            "auth": bool(ret >= 0.7 and mid_ls > 0),
            "oo_pos": bool(ic_oo.mean() > 0 and ic_tr.mean() > 0),
            "min_cell": mn, "min_cell_n": mn_n, "min_cell_name": mn_cell, "min_cell_t": mn_t,
            # 硬反号 = 最差格均值 < -0.01 且 t < -1.5; 零附近噪声不算反号
            "no_flip": bool(not (mn < -0.01 and mn_t < -1.5)),
        })
    adf = pd.DataFrame(stageA)

    # ── 阶段一总表 ──
    print("\n" + "=" * 118)
    print("【阶段一】设计空间全扫描 (加速窗口网格 + 归一化变体; 方向=结构性 +1)")
    print("=" * 118)
    print(f"  {'候选':<16} {'IC':>8} {'OOS_t':>7} {'训练IC':>8} {'OOS_IC':>8} "
          f"{'真伪保留':>8} {'midLS净':>9} {'A真伪':>5} {'B双段':>5} "
          f"{'最差格':>8} {'最差格名':<14} {'C无反号':>6}")
    for _, r in adf.iterrows():
        flag = "★" if (r["auth"] and r["oo_pos"] and r["no_flip"]) else " "
        print(f"  {r['name']:<16} {r['ic']:>+8.4f} {r['t_oo']:>+7.1f} {r['ic_tr']:>+8.4f} "
              f"{r['ic_oo']:>+8.4f} {r['retention']:>8.2f} {r['mid_ls']:>+9.2f} "
              f"{'✓' if r['auth'] else '✗':>5} {'✓' if r['oo_pos'] else '✗':>5} "
              f"{r['min_cell']:>+8.4f} {r['min_cell_name']:<14} "
              f"{'✓' if r['no_flip'] else '✗':>6} {flag}")

    passers = adf[(adf["auth"]) & (adf["oo_pos"]) & (adf["no_flip"])]["name"].tolist()
    print(f"\n  三关全过: {passers if passers else '无'}")

    # ── 阶段二: 幸存者 + 基线 深评 ──
    deep = [n for n in dict.fromkeys(["accel_24_72"] + passers) if n in panels_close]
    print("\n" + "=" * 118)
    print(f"【阶段二】深评 (LS/TILT 经济性 + Gate ON 填空 + 冗余度): {deep}")
    print("=" * 118)
    base_daily = None
    deep_rows = []
    for name in deep:
        pc = panels_close[name]
        sign = 1.0
        ic_c = ic_by_ts(pc)
        cut = ic_c.index[int(len(ic_c) * 0.7)]
        oos_ts = set(ic_c[ic_c.index >= cut].index)
        rec = {"name": name}
        for mode in ("LS", "TILT"):
            trades, to = portfolio_daily(pc, data, sign, mode)
            if trades.empty:
                continue
            trades["date"] = pd.to_datetime(trades["date"]).dt.date
            daily = trades.groupby("date")["ret"].mean()
            daily.index = pd.to_datetime(daily.index)
            daily_oos = daily[daily.index.isin(oos_ts)]
            if name == "accel_24_72" and mode == "LS":
                base_daily = daily - sum(FEE_A) / 1e4
            for fee_label, fee in (("A", FEE_A), ("B", FEE_B)):
                d_fee = daily - sum(fee) / 1e4
                m = metrics(d_fee)
                m_o = metrics(daily_oos - sum(fee) / 1e4)
                rec[f"{mode}_{fee_label}_mean"] = m["mean_bp"] if m else np.nan
                rec[f"{mode}_{fee_label}_oos"] = m_o["mean_bp"] if m_o else np.nan
                rec[f"{mode}_{fee_label}_sharpe"] = m["sharpe"] if m else np.nan
            # Gate ON 填空 (fee A, LS)
            d_a = daily - sum(FEE_A) / 1e4
            on_days = [d for d in d_a.index if gate_map.get(d.date()) == "ON"]
            rec["on_mean"] = float(d_a.reindex(on_days).mean() * 1e4) if on_days else np.nan
            sw, base = [], []
            for d in sorted(gate_map.keys()):
                b = d_a.get(pd.Timestamp(d), 0.0)
                ic_ = inc_daily.get(d, 0.0)
                if gate_map[d] == "ON":
                    sw.append(b)
                    base.append(0.0)
                else:
                    sw.append(ic_)
                    base.append(ic_)
            m_b, m_s = metrics(pd.Series(base), 252), metrics(pd.Series(sw), 252)
            rec["delta_pp"] = (m_s["cum"] - m_b["cum"]) * 100 if (m_s and m_b) else np.nan
        deep_rows.append(rec)
    ddf = pd.DataFrame(deep_rows)

    print(f"\n  {'候选':<16} {'LS@A':>8} {'LS@B':>8} {'LS@A_OOS':>9} {'TILT@A':>8} "
          f"{'ON填空':>8} {'切换增量':>9}")
    for _, r in ddf.iterrows():
        print(f"  {r['name']:<16} {r.get('LS_A_mean', np.nan):>+8.1f} {r.get('LS_B_mean', np.nan):>+8.1f} "
              f"{r.get('LS_A_oos', np.nan):>+9.1f} {r.get('TILT_A_mean', np.nan):>+8.1f} "
              f"{r.get('on_mean', np.nan):>+8.1f} {r.get('delta_pp', np.nan):>+8.2f}pp")

    # 冗余度: 与基线 (accel_24_72) 及现役的日收益相关
    print("\n  ── 冗余度 (LS@A 日收益相关) ──")
    corr_rows = []
    for name in deep:
        pc = panels_close[name]
        trades, _ = portfolio_daily(pc, data, 1.0, "LS")
        trades["date"] = pd.to_datetime(trades["date"]).dt.date
        d = trades.groupby("date")["ret"].mean() - sum(FEE_A) / 1e4
        d.index = pd.to_datetime(d.index)
        if base_daily is not None and name != "accel_24_72":
            idx = d.index.intersection(base_daily.index)
            c_base = float(d.loc[idx].corr(base_daily.loc[idx])) if len(idx) > 2 else np.nan
        else:
            c_base = 1.0
        idx2 = d.index.intersection(pd.to_datetime(inc_daily.index))
        c_inc = float(d.loc[idx2].corr(inc_daily.loc[idx2])) if len(idx2) > 2 else np.nan
        corr_rows.append((name, c_base, c_inc))
        print(f"  {name:<16} vs基线 {c_base:+.3f} | vs现役 {c_inc:+.3f}")

    # 组合候选: rel_strength_24 + range_pos_24 (若可用)
    if rp_panel is not None and not rp_panel.empty:
        cpanel = combo_panel(rs_panel, rp_panel)
        trades, _ = portfolio_daily(cpanel, data, 1.0, "LS")
        if not trades.empty:
            trades["date"] = pd.to_datetime(trades["date"]).dt.date
            daily = trades.groupby("date")["ret"].mean()
            daily.index = pd.to_datetime(daily.index)
            d_a = daily - sum(FEE_A) / 1e4
            on_days = [d for d in d_a.index if gate_map.get(d.date()) == "ON"]
            sw, base = [], []
            for d in sorted(gate_map.keys()):
                b = d_a.get(pd.Timestamp(d), 0.0)
                ic_ = inc_daily.get(d, 0.0)
                if gate_map[d] == "ON":
                    sw.append(b)
                    base.append(0.0)
                else:
                    sw.append(ic_)
                    base.append(ic_)
            m_s, m_b = metrics(pd.Series(sw), 252), metrics(pd.Series(base), 252)
            print(f"\n  [组合] rs+rp 等权: LS@A {metrics(d_a)['mean_bp']:+.1f}bp/日 | "
                  f"ON填空 {d_a.reindex(on_days).mean()*1e4:+.1f}bp/日 | "
                  f"切换增量 {(m_s['cum']-m_b['cum'])*100:+.2f}pp | Sharpe {m_b['sharpe']:.2f}→{m_s['sharpe']:.2f}")

    # ── 报告 ──
    lines = [
        "# XNLH Gen3 因子进化研究报告 — 趋势加速度设计空间扫描", "",
        "- **脚本**: `quant/research/gen3_evolution_study.py` | **命令**: `python quant/research/gen3_evolution_study.py`",
        "- **数据**: hyperliquid_1h.db (61 只, 截止 2026-09-06 15:00 UTC, mode=ro); 面包度=alpha_os.db 生产同源",
        "- **进化逻辑**: Gen1 94原始因子 → 真伪筛 → Gen2 rel_strength_24 (24,72) → Gen3 加速度窗口网格+归一化变体",
        "- **纪律管线**: Gate-A 真伪(保留率≥0.7且midLS净>0) / Gate-B 训练OOS双段同号 / Gate-C 状态无反号 / "
        "Gate-D 经济双费率 / Gate-E Gate ON 填空 / Gate-F 家族冗余度", "",
        "## 阶段一: 全扫描", "",
        "| 候选 | IC | OOS_t | 训练IC | OOS_IC | 真伪保留 | midLS净 | 真伪 | 双段 | 最差格 | 无反号 |",
        "|:---|---:|---:|---:|---:|---:|---:|:---:|:---:|---:|:---:|"]
    for _, r in adf.iterrows():
        lines.append(f"| {r['name']} | {r['ic']:+.4f} | {r['t_oo']:+.1f} | {r['ic_tr']:+.4f} | "
                     f"{r['ic_oo']:+.4f} | {r['retention']:.2f} | {r['mid_ls']:+.2f} | "
                     f"{'✓' if r['auth'] else '✗'} | {'✓' if r['oo_pos'] else '✗'} | "
                     f"{r['min_cell']:+.4f} ({r['min_cell_name']}) | {'✓' if r['no_flip'] else '✗'} |")
    lines += ["", f"**三关全过**: {', '.join(passers) if passers else '无'}", "",
              "## 阶段二: 深评 (经济性 + 填空 + 冗余)", "",
              "| 候选 | LS@A | LS@B | LS@A_OOS | TILT@A | ON填空 | 切换增量 | vs基线相关 | vs现役相关 |",
              "|:---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    corr_map = {n: (cb, ci) for n, cb, ci in corr_rows}
    for _, r in ddf.iterrows():
        cb, ci = corr_map.get(r["name"], (np.nan, np.nan))
        lines.append(f"| {r['name']} | {r.get('LS_A_mean', np.nan):+.1f} | {r.get('LS_B_mean', np.nan):+.1f} | "
                     f"{r.get('LS_A_oos', np.nan):+.1f} | {r.get('TILT_A_mean', np.nan):+.1f} | "
                     f"{r.get('on_mean', np.nan):+.1f} | {r.get('delta_pp', np.nan):+.2f}pp | "
                     f"{cb:+.3f} | {ci:+.3f} |")
    lines += ["", "## 口径与边界", "",
              "- 加速因子方向为结构性 +1 (高加速度做多), 未做事后翻号 (防数据挖掘)。",
              "- mid 真伪检验 = 因子与前向收益均以 (H+L)/2 计 (auth_scan 同源思路); LS 净为平价成本近似。",
              "- h=3 重叠前向 → t 值为乐观上界; regime 标签事后计算; Gate ON n=15 天 / 2 段。",
              "- 加速窗口族内候选互相高度相关属预期 (Gate-F 用于选代表, 非重复计入)。",
              "- 研究边界: 只读沙盒, 不构成生产变更指令。", ""]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n📄 报告已导出: {REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
