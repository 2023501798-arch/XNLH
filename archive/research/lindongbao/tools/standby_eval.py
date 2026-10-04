#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Standby Eval — 后备因子评估框架 (自研口径)
============================================
设计出发点: **不套用通用因子筛选标准** (IC/ICIR 是为"选股因子"设计的),
           而是直接回答后备因子的唯一核心问题:

    「现役 dual_mode_1h 失效时, 它能不能接棒?」

评估维度 (自研):
  1. **经济性**: 目标窗口净收益 (bp/笔, 已扣费, 市价入+挂单出)
  2. **风险**:   年化 Sharpe / 最大回撤 / 收益分布
  3. **互补性** ★核心★:
       - 与 dual_mode_1h 的**逐日收益相关性** (低相关才能分散)
       - **场景互补**: 在现役亏损的日子, 后备因子是否赚钱?
       - **联合曲线**: 两者等权叠加后的 Sharpe (是否优于单用现役)
  4. **稳健性**: OOS 分段 (前 70% / 后 30%)

口径说明:
  - 数据: Hyperliquid XYZ- (生产同源), 工作日, 目标窗口 = 震荡反抽 × Gate OFF
  - 现役收益: build_breakout_opening_signal 物理同源, 持有 hold bar
  - 后备收益: 市价入场 (次 bar open) + 持有 hold bar 出场

只读连接 (mode=ro)。
用法:
  python quant/research/lindongbao/tools/standby_eval.py --factor ema_dist_24_rev
  python quant/research/lindongbao/tools/standby_eval.py --factor ema_dist_24_rev --max-symbols 5
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent      # quant/research/lindongbao
_RESEARCH = _HERE.parents[1]                     # quant/research
_QUANT_DIR = _RESEARCH.parent                # quant
_GARDEN = _RESEARCH / "hanging_garden"       # 空中花园 (maker_execution_sim 2026-09-13 迁入)
for p in [str(_QUANT_DIR), str(_RESEARCH), str(_GARDEN), str(_HERE)]:
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)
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

from factor_lab import find_available_db, load_universe_data, extract_factor_series
from regime_profiler import load_symbols, load_breadth_state
from regime_factor_lab import build_regime_frame, CUSTOM
from maker_execution_sim import prepare_ctx, factor_sign, build_panel
from trading.signal_builder import build_breakout_opening_signal

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def incumb_trades(data, hold=3):
    """现役 dual_mode_1h: 逐笔 (每日每标的首次信号)"""
    rows = []
    for sym, df in data.items():
        try:
            d = build_breakout_opening_signal(sym, df)
        except Exception:
            continue
        if d is None or d.empty:
            continue
        d = d.reset_index(drop=True)
        d["ts"] = pd.to_datetime(d["ts"])
        d = d[d["ts"].dt.dayofweek < 5]
        if d.empty:
            continue
        d = d.reset_index(drop=True)   # 过滤后重置索引, 保证位置语义正确
        d["date"] = d["ts"].dt.date
        seen = set()
        for k in list(d.index[d["signal"] != 0]):
            dt = d.loc[k, "date"]
            if dt in seen:
                continue
            seen.add(dt)
            sig = int(d.loc[k, "signal"])
            tgt = min(k + hold, len(d) - 1)
            r = (float(d.loc[tgt, "close"]) / float(d.loc[k, "close"]) - 1.0) * sig
            # ts / exit_ts 供容量模拟使用 (2026-09-13 新增, 向后兼容)
            rows.append({"date": dt, "symbol": sym, "ret": r,
                         "ts": d.loc[k, "ts"], "exit_ts": d.loc[tgt, "ts"],
                         "dir": sig})
    return pd.DataFrame(rows)


def backup_trades(name, data, hold=3, delta_bp=10.0, max_wait=2,
                  taker_bp=0.9, exit_bp=0.3, max_symbols=5):
    """后备因子: 市价入 (次 bar open) + 持有 hold bar 出场"""
    idx_map, _ = prepare_ctx(data)
    p = build_panel(name, data, hold)      # 含 factor + fwd + 周末过滤 + date
    if p.empty:
        return pd.DataFrame()
    sign = factor_sign(p)
    p = p.copy()
    p["rk"] = p.groupby("ts")["factor"].rank(pct=True)
    sig = p[(p["rk"] >= 0.8) | (p["rk"] <= 0.2)].copy()
    if sig.empty:
        return pd.DataFrame()
    if max_symbols and max_symbols > 0:
        sig["dev"] = (sig["rk"] - 0.5).abs()
        sig = (sig.sort_values("dev", ascending=False)
               .groupby("ts").head(max_symbols).drop(columns=["dev"]))
    sig["dir"] = np.where(sig["rk"] >= 0.8, 1, -1) * sign

    fee = (taker_bp + exit_bp) / 1e4
    out = []
    for row in sig.itertuples():
        sym, ts, d = row.symbol, row.ts, row.dir
        i = idx_map.get(sym, {}).get(ts)
        if i is None:
            continue
        df = data[sym]
        if i + 1 >= len(df):
            continue
        entry = float(df["open"].iloc[i + 1])
        if not np.isfinite(entry) or entry <= 0:
            continue
        ex = min(i + 1 + hold, len(df) - 1)
        exit_p = float(df["close"].iloc[ex])
        r = (exit_p / entry - 1.0) * d - fee
        out.append({"date": ts.date(), "symbol": sym, "ret": r})
    return pd.DataFrame(out)


def metrics(daily, label, periods_per_year=8 * 252):
    if daily.empty:
        return {}
    m, s = float(daily.mean()), float(daily.std())
    eq = pd.Series(np.insert((1 + daily).cumprod().to_numpy(), 0, 1.0))   # [R07]
    dd = float((eq / eq.cummax() - 1).min())
    return {
        "label": label, "days": len(daily),
        "mean_bp": m * 1e4, "std_bp": s * 1e4,
        "sharpe": m / (s + 1e-12) * np.sqrt(periods_per_year),
        "mdd": dd, "win": float((daily > 0).mean()),
        "cum": float(eq.iloc[-1] - 1),
    }


def main():
    ap = argparse.ArgumentParser(description="后备因子评估 (自研口径: 以互补性为核心)")
    ap.add_argument("--db", type=str, default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--factor", type=str, default="ema_dist_24_rev")
    ap.add_argument("--hold", type=int, default=3)
    ap.add_argument("--max-symbols", type=int, default=5)
    ap.add_argument("--min-bars", type=int, default=2000)
    ap.add_argument("--target-regime", type=str, default="震荡反抽")
    ap.add_argument("--target-gate", type=str, default="OFF")
    ap.add_argument("--report", type=str, default=None)
    args = ap.parse_args()

    db_path = find_available_db(args.db)
    print("🔬 Standby Eval — 后备因子评估 (自研口径)")
    print(f"  数据源: {db_path}")
    print(f"  候选因子: {args.factor}  (每期最多 {args.max_symbols} 标的)")
    print(f"  目标窗口: [{args.target_regime}] × Gate [{args.target_gate}]")

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, args.min_bars)
    finally:
        conn.close()
    data = load_universe_data(db_path, syms)
    regime_df = build_regime_frame(db_path, args.min_bars)
    # ⚠️ 面包度口径修正 (2026-09-11): 门禁状态必须用**生产数据源 alpha_os.db**
    # (206 全宇宙) 计算, 不能用研究用的 hyperliquid_1h.db — 两者 B 序列不同,
    # 会算出完全不同的停手日期 (实测: HL 库算出 4月底/7月中, 生产实际是
    # 5月中/8月中)。check_breadth.load_breadth 默认吃 alpha_os.db 口径。
    breadth_db = _QUANT_DIR / "data" / "alpha_os.db"
    gate_df, _ = load_breadth_state(str(breadth_db), list(regime_df.index))
    print(f"  面包度源: {breadth_db.name} (生产同源) | "
          f"Gate ON {int((gate_df['gate'] == 'ON').sum())} 天")
    print(f"  标的 {len(data)} 只 | 工作日 {len(regime_df)} 天\n")

    # 目标窗口的日期集合
    win = regime_df[(regime_df["regime"] == args.target_regime)]
    win = win.merge(gate_df, left_index=True, right_on="date", how="left")
    win = win[win["gate"] == args.target_gate]
    win_dates = set(pd.to_datetime(win["date"]).dt.date)
    print(f"  目标窗口: {len(win_dates)} 天")

    # --- 现役 ---
    it = incumb_trades(data, args.hold)
    it["date"] = pd.to_datetime(it["date"]).dt.date
    it_w = it[it["date"].isin(win_dates)]
    inc_daily = it_w.groupby("date")["ret"].mean() if not it_w.empty else pd.Series(dtype=float)

    # --- 后备 ---
    bt = backup_trades(args.factor, data, args.hold, max_symbols=args.max_symbols)
    if not bt.empty:
        bt["date"] = pd.to_datetime(bt["date"]).dt.date
        bt_w = bt[bt["date"].isin(win_dates)]
        bak_daily = bt_w.groupby("date")["ret"].mean()
    else:
        bak_daily = pd.Series(dtype=float)

    # 对齐到同一批日子
    idx = inc_daily.index.intersection(bak_daily.index)
    inc_d = inc_daily.loc[idx].sort_index()
    bak_d = bak_daily.loc[idx].sort_index()

    print("\n" + "=" * 90)
    print("【1】经济性与风险 (目标窗口, 逐日组合收益)")
    print("=" * 90)
    rows = [metrics(inc_d, "现役 dual_mode_1h"), metrics(bak_d, f"后备 {args.factor}"),
            metrics((inc_d + bak_d) / 2.0, "等权叠加")]
    print(f"  {'方案':<26} {'天数':>5} {'日均bp':>9} {'波动bp':>9} {'年化Sharpe':>11} "
          f"{'MDD':>9} {'胜率':>7} {'累计':>9}")
    print("  " + "-" * 92)
    for r in rows:
        if not r:
            continue
        print(f"  {r['label']:<26} {r['days']:>5} {r['mean_bp']:>+9.2f} {r['std_bp']:>9.1f} "
              f"{r['sharpe']:>11.2f} {r['mdd']:>8.1%} {r['win']:>6.1%} {r['cum']:>+8.1%}")

    print("\n" + "=" * 90)
    print("【2】★核心★ 互补性分析")
    print("=" * 90)
    corr = float(inc_d.corr(bak_d)) if len(idx) > 2 else np.nan
    print(f"  逐日收益相关系数 (现役 vs 后备): {corr:+.4f}")
    if abs(corr) < 0.3:
        verdict = "✅ 低相关, 具备分散价值"
    elif corr < -0.2:
        verdict = "✅ 负相关 — 现役失效时后备顶上, 极佳互补"
    else:
        verdict = "⚠️ 正相关偏高, 分散价值有限"
    print(f"    → {verdict}")

    inc_loss = inc_d[inc_d < 0]
    if len(inc_loss):
        bak_in_loss = bak_d.reindex(inc_loss.index)
        print(f"\n  现役亏损日 ({len(inc_loss)} 天):")
        print(f"    现役 平均 {inc_loss.mean()*1e4:+.1f} bp | "
              f"后备同期 平均 {bak_in_loss.mean()*1e4:+.1f} bp | "
              f"后备为正占比 {(bak_in_loss > 0).mean():.1%}")
        print(f"    → {'✅ 现役失血时后备能补位' if bak_in_loss.mean() > 0 else '❌ 现役亏时后备也亏, 无补位效果'}")
    inc_win = inc_d[inc_d > 0]
    if len(inc_win):
        bak_in_win = bak_d.reindex(inc_win.index)
        print(f"\n  现役盈利日 ({len(inc_win)} 天):")
        print(f"    现役 平均 {inc_win.mean()*1e4:+.1f} bp | "
              f"后备同期 平均 {bak_in_win.mean()*1e4:+.1f} bp")

    print("\n" + "=" * 90)
    print("【3】稳健性: OOS 分段 (前 70% / 后 30%)")
    print("=" * 90)
    n = len(idx)
    if n >= 20:
        cut = int(n * 0.7)
        s1, s2 = slice(0, cut), slice(cut, n)
        print(f"  {'方案':<26} {'段':<8} {'天数':>5} {'日均bp':>9} {'Sharpe':>9}")
        print("  " + "-" * 66)
        for lbl, ser in [("现役", inc_d), (f"后备", bak_d), ("叠加", (inc_d + bak_d) / 2)]:
            for seg, sl in [("训练", s1), ("OOS", s2)]:
                sub = ser.iloc[sl]
                m, sd = float(sub.mean()), float(sub.std())
                sh = m / (sd + 1e-12) * np.sqrt(8 * 252)
                print(f"  {lbl:<26} {seg:<8} {len(sub):>5} {m*1e4:>+9.2f} {sh:>9.2f}")
    else:
        print(f"  样本不足 ({n} 天)")

    print("\n" + "=" * 90)
    print("【4】无前视状态判定验证 (用 lag 日前状态预判当日)")
    print("=" * 90)
    post = regime_df["regime"].copy()
    gate_series = gate_df.set_index("date")["gate"] if "date" in gate_df.columns else gate_df["gate"]
    best_lag, best_cfg = None, None
    for lag in [1, 2, 3, 5]:
        pred = post.shift(lag)
        v = pred.notna()
        acc = float((post[v] == pred[v]).mean())
        pred_win = set(pd.to_datetime(pred[(pred == args.target_regime) & v].index).date)
        hit = len(pred_win & win_dates)
        miss = len(win_dates - pred_win)
        extra = len(pred_win - win_dates)
        precision = hit / max(hit + extra, 1)
        recall = hit / max(len(win_dates), 1)
        print(f"  lag={lag}: 全体准确率 {acc:>5.1%} | 目标窗口 命中 {hit:>2}/{len(win_dates)} "
              f"(召回 {recall:>5.1%}) | 漏 {miss:>2} | 误入 {extra:>2} (精确 {precision:>5.1%})")

    # 切换策略: 预测为目标窗口 且 Gate OFF → 后备; 否则 → 现役
    print(f"\n  ── 切换策略回测 (lag=1, 全工作日) ──")
    inc_all = it.groupby("date")["ret"].mean()
    bak_all = bt.groupby("date")["ret"].mean() if not bt.empty else pd.Series(dtype=float)
    inc_all.index = pd.to_datetime(inc_all.index)
    bak_all.index = pd.to_datetime(bak_all.index)
    pred1 = post.shift(1)
    gate_map = dict(zip(pd.to_datetime(gate_df["date"]), gate_df["gate"]))
    days_all = sorted(set(inc_all.index) | set(bak_all.index))
    rows_sw = {"always_inc": [], "always_bak": [], "switch": [], "overlay": []}
    for d in days_all:
        dn = pd.Timestamp(d).normalize()
        is_bak = (pred1.get(dn) == args.target_regime) and (gate_map.get(dn, "OFF") == "OFF")
        ic, bk = inc_all.get(d, 0.0), bak_all.get(d, 0.0)
        rows_sw["always_inc"].append(ic)
        rows_sw["always_bak"].append(bk)
        rows_sw["overlay"].append((ic + bk) / 2.0)
        rows_sw["switch"].append(bk if is_bak else ic)
    print(f"  {'方案':<28} {'天数':>5} {'日均bp':>9} {'波动bp':>9} {'年化Sharpe':>11} {'MDD':>8} {'累计':>9}")
    print("  " + "-" * 84)
    for k, lbl in [("always_inc", "始终现役"), ("always_bak", "始终后备"),
                   ("overlay", "等权叠加 (无需预测状态)"),
                   ("switch", "无前视切换 (lag=1)")]:
        ser = pd.Series(rows_sw[k])
        r = metrics(ser, lbl, periods_per_year=252)
        if r:
            print(f"  {lbl:<28} {r['days']:>5} {r['mean_bp']:>+9.2f} {r['std_bp']:>9.1f} "
                  f"{r['sharpe']:>11.2f} {r['mdd']:>7.1%} {r['cum']:>+8.1%}")

    print("\n" + "=" * 100)
    print("【5】全工作日 OOS 稳健性 (4 段切分, 检验叠加优势是否依赖特定时段)")
    print("=" * 100)
    n_all = len(days_all)
    if n_all >= 40:
        n_seg = 4
        seg_size = n_all // n_seg
        segs = [(f"段{i+1}", slice(i * seg_size, (i + 1) * seg_size)) for i in range(n_seg)]
        segs[-1] = (f"段{n_seg}", slice((n_seg - 1) * seg_size, n_all))
        plan_labels = [("always_inc", "现役"), ("always_bak", "后备"),
                       ("overlay", "叠加"), ("switch", "切换")]
        print(f"  {'段':<6} {'日期区间':<24} " + " ".join(f"{l:>13}" for _, l in plan_labels))
        print("  " + "-" * 96)
        seg_scores = {k: [] for k, _ in plan_labels}
        for name, sl in segs:
            rng = (f"{pd.Timestamp(days_all[sl.start]).date()}"
                   f"~{pd.Timestamp(days_all[sl.stop - 1]).date()}")
            cells = []
            for k, _ in plan_labels:
                ser = pd.Series(rows_sw[k]).iloc[sl]
                m, sd = float(ser.mean()), float(ser.std())
                sh = m / (sd + 1e-12) * np.sqrt(252)
                seg_scores[k].append(sh)
                cells.append(f"{m*1e4:>+6.1f}/{sh:>5.2f}")
            print(f"  {name:<6} {rng:<24} " + " ".join(f"{c:>13}" for c in cells))
        print("\n  格式: 日均bp / 年化Sharpe")
        print(f"\n  ── 稳健性汇总 ──")
        for k, l in plan_labels:
            s = pd.Series(seg_scores[k])
            print(f"  {l:<8} 各段Sharpe 均值 {s.mean():>6.2f} | 标准差 {s.std():>5.2f} | "
                  f"最低 {s.min():>6.2f} | 为正段数 {(s > 0).sum()}/{len(s)}")
        ov = pd.Series(seg_scores["overlay"])
        ic = pd.Series(seg_scores["always_inc"])
        win = int((ov > ic).sum())
        print(f"\n  叠加 vs 现役: {win}/{len(ov)} 段 Sharpe 更优 "
              f"→ {'✅ 叠加稳定占优' if win >= 3 else '⚠️ 优势不稳定'}")
    else:
        print(f"  样本不足 ({n_all} 天)")

    print("\n" + "=" * 100)
    print("【6】Gate ON 填空方案 (实盘口径: ON 日现役停手 → 资金闲置, 备用顶上?)")
    print("=" * 100)
    gate_map_all = dict(zip(pd.to_datetime(gate_df["date"]), gate_df["gate"]))
    on_days = [d for d in days_all if gate_map_all.get(pd.Timestamp(d), "OFF") == "ON"]
    off_days = [d for d in days_all if gate_map_all.get(pd.Timestamp(d), "OFF") != "ON"]
    tot = max(len(days_all), 1)
    print(f"  Gate ON  (实盘现役停手) {len(on_days):>3} 天 ({len(on_days)/tot:>5.1%}) | "
          f"Gate OFF (现役交易) {len(off_days):>3} 天 ({len(off_days)/tot:>5.1%})")

    if on_days:
        bk_on = pd.Series([bak_all.get(d, 0.0) for d in on_days])
        print(f"\n  ── Gate ON 期间单独看 (实盘这 {len(on_days)} 天现役收益 = 0) ──")
        print(f"    备用因子: 日均 {bk_on.mean()*1e4:>+7.2f} bp | 波动 {bk_on.std()*1e4:>6.1f} bp | "
              f"胜率 {(bk_on > 0).mean():>5.1%} | 累计 {(1 + bk_on).prod() - 1:>+7.2%}")
        print(f"    → {'✅ ON 期备用为正, 填空可行' if bk_on.mean() > 0 else '❌ ON 期备用为负, 填空无益'}")

    rows_real = {"real_inc": [], "fill": [], "mix": []}
    for d in days_all:
        dn = pd.Timestamp(d)
        is_on = gate_map_all.get(dn, "OFF") == "ON"
        ic, bk = inc_all.get(d, 0.0), bak_all.get(d, 0.0)
        rows_real["real_inc"].append(0.0 if is_on else ic)              # 现状: ON 日空仓
        rows_real["fill"].append(bk if is_on else ic)                    # 填空: ON 日换备用
        rows_real["mix"].append(bk if is_on else (ic + bk) / 2.0)        # 填空+OFF日叠加
    print(f"\n  {'方案':<36} {'天数':>5} {'日均bp':>9} {'Sharpe':>8} {'MDD':>8} {'累计':>9}")
    print("  " + "-" * 82)
    for k, lbl in [("real_inc", "① 实盘现状 (ON 日空仓, 无备用)"),
                   ("fill", "② 填空 (ON 日 → 备用)"),
                   ("mix", "③ 填空 + OFF 日叠加")]:
        ser = pd.Series(rows_real[k])
        r = metrics(ser, lbl, periods_per_year=252)
        if r:
            print(f"  {lbl:<36} {r['days']:>5} {r['mean_bp']:>+9.2f} {r['sharpe']:>8.2f} "
                  f"{r['mdd']:>7.1%} {r['cum']:>+8.1%}")
    base = metrics(pd.Series(rows_real["real_inc"]), "b", periods_per_year=252)
    for k, l in [("fill", "②"), ("mix", "③")]:
        rr = metrics(pd.Series(rows_real[k]), l, periods_per_year=252)
        if base and rr:
            print(f"\n  {l} vs 现状: 累计 {base['cum']:>+.1%} → {rr['cum']:>+.1%} "
                  f"(增量 {(rr['cum'] - base['cum']) * 100:>+.2f} pp) | "
                  f"Sharpe {base['sharpe']:.2f} → {rr['sharpe']:.2f}")

    print("\n" + "=" * 100)
    print("【7】门禁停手日逐日明细 (现役被迫空仓 → 备用因子能补多少?)")
    print("=" * 100)
    if on_days:
        print(f"  {'日期':<12} {'星期':<5} {'现役若交易':>11} {'现役实际':>10} "
              f"{'备用因子':>11} {'停手避损':>10}")
        print("  " + "-" * 64)
        s_ic = s_bk = 0.0
        for d in on_days:
            dn = pd.Timestamp(d)
            ic = inc_all.get(d, 0.0) * 1e4
            bk = bak_all.get(d, 0.0) * 1e4
            s_ic += ic
            s_bk += bk
            print(f"  {str(dn.date()):<12} {dn.strftime('%a'):<5} {ic:>+11.2f} "
                  f"{0.0:>+10.2f} {bk:>+11.2f} {-ic:>+10.2f}")
        print("  " + "-" * 64)
        n_on = len(on_days)
        print(f"  {'合计':<12} {'':<5} {s_ic:>+11.1f} {0.0:>+10.1f} "
              f"{s_bk:>+11.1f} {-s_ic:>+10.1f}")
        print("\n  ── 解读 (单位 bp = 当日每笔平均净收益) ──")
        verdict = "✅ 停手躲掉亏损" if s_ic < 0 else "⚠️ 停手踏空收益"
        print(f"  ① 停手决策: 现役若在这 {n_on} 天照常交易 = {s_ic:>+.1f} bp → {verdict} {abs(s_ic):.1f} bp")
        print(f"  ② 备用补位: 备用因子在这 {n_on} 天 = {s_bk:>+.1f} bp "
              f"(日均 {s_bk / n_on:>+.2f} bp, 胜率 "
              f"{sum(1 for d in on_days if bak_all.get(d, 0.0) > 0) / n_on:.1%})")
        print(f"  ③ 填空净效果: 实盘现状这 {n_on} 天贡献 0 bp → 填空后 {s_bk:>+.1f} bp")
    else:
        print("  无 Gate ON 日")

    print("\n" + "=" * 100)
    print("【8】置换检验: 目标窗口的收益优势是机制还是噪声?")
    print("=" * 100)
    rng = np.random.default_rng(20260912)
    for lbl, ser, obs_days in [("备用因子 @ 目标窗口", bak_all, bak_d),
                               ("现役     @ 目标窗口", inc_all, inc_d)]:
        if len(obs_days) < 5:
            print(f"  {lbl}: 样本不足 ({len(obs_days)} 天)")
            continue
        arr = ser.dropna().values
        n_w = len(obs_days)
        obs = float(obs_days.mean())
        null = np.array([
            arr[rng.choice(len(arr), min(n_w, len(arr)), replace=False)].mean()
            for _ in range(5000)])
        pval = float((null >= obs).mean())
        verdict = "✅ 显著 (机制性)" if pval < 0.05 else "❌ 不显著 (与随机抽天数无异)"
        print(f"  {lbl}: n={n_w} 观测 {obs*1e4:>+7.2f} bp | 零分布 "
              f"中位 {np.median(null)*1e4:>+6.2f} / "
              f"95分位 {np.percentile(null, 95)*1e4:>+6.2f} bp | "
              f"p={pval:.4f} {verdict}")
    print(f"\n  零分布 = 从全样本 {len(bak_all)} 天里随机抽同样天数, 重复 5000 次")
    print(f"  目标窗口 = [{args.target_regime}] × Gate [{args.target_gate}]")

    print(f"\n  ── 组合显著性 (单样本 t 检验, H0: 日均 = 0) ──")
    for lbl, ser in [("备用因子", bak_d), ("现役", inc_d),
                     ("等权叠加", (inc_d + bak_d) / 2.0)]:
        n_ = len(ser)
        if n_ < 3:
            continue
        t_ = float(ser.mean() / (ser.std(ddof=1) / np.sqrt(n_) + 1e-12))
        sig = "✅" if abs(t_) > 1.96 else "❌ 不显著"
        print(f"    {lbl:<10} n={n_:>3} 日均 {ser.mean()*1e4:>+7.2f} bp | "
              f"波动 {ser.std()*1e4:>6.1f} bp | t={t_:>6.2f} {sig}")

    if args.report:
        p = Path(args.report)
        p.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# 后备因子评估报告 (自研口径)", "",
            f"- **候选因子**: `{args.factor}`",
            f"- **目标窗口**: `{args.target_regime}` × Gate `{args.target_gate}`",
            f"- **样本**: `{len(idx)}` 天, 每期最多 `{args.max_symbols}` 标的",
            "", "## 经济性与风险", "",
            "| 方案 | 天数 | 日均bp | 波动bp | 年化Sharpe | MDD | 胜率 | 累计 |",
            "|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|",
        ]
        for r in rows:
            if not r:
                continue
            lines.append(f"| `{r['label']}` | {r['days']} | `{r['mean_bp']:+.2f}` | "
                         f"`{r['std_bp']:.1f}` | `{r['sharpe']:.2f}` | `{r['mdd']:.1%}` | "
                         f"`{r['win']:.1%}` | `{r['cum']:+.1%}` |")
        lines += ["", "## 互补性", "",
                  f"- **逐日收益相关性**: `{corr:+.4f}`",
                  f"- **现役亏损日均值**: `{inc_loss.mean()*1e4:+.1f}` bp" if len(inc_loss) else "",
                  f"- **后备在现役亏损日的均值**: "
                  f"`{bak_d.reindex(inc_loss.index).mean()*1e4:+.1f}` bp" if len(inc_loss) else ""]
        p.write_text("\n".join(lines), encoding="utf-8")
        print(f"\n📄 报告已导出: {p}")


if __name__ == "__main__":
    main()
