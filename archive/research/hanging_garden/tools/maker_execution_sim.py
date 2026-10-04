#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Maker Execution Sim — 挂单执行模拟 (后备因子研究 Step 2)
==========================================================
把"因子理论收益"转化为"挂单可执行收益"。

为什么必须做这个:
  前面 regime_factor_lab 算出的 +20 bp/笔, 建立在"以 close 成交"的假设上。
  真实挂单有三重约束:
    1. **价格必须触及挂单价** 才成交 (否则空仓, 收益 = 0)
    2. **挂单有效期有限** (超过 N 根 bar 未成交则撤单)
    3. **低流动性 bar 无对手方** (2026-09-11 实证: 周末做市商不工作)

模拟流程 (每个信号):
  1. 因子在 Q5 → 做多, 在 close*(1-δ) 挂买单
     因子在 Q1 → 做空, 在 close*(1+δ) 挂卖单
  2. 后续 max_wait 根 bar 内, 若 low<=挂单价(多)/high>=挂单价(空) → 成交
     (可选: 要求该 bar 量比 >= min_vol_ratio, 模拟"无对手方则不成交")
  3. 成交后持有 hold 根 bar, 以 close 出场
  4. 成本按 maker 单边费率计提

输出: 成交率 | 成交单净收益 | 全信号净收益(未成交记 0) | δ 参数扫描

只读连接 (mode=ro)。
用法:
  python quant/research/maker_execution_sim.py --factor ema_dist_24_rev
  python quant/research/maker_execution_sim.py --scan          # δ 参数扫描
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent            # quant/research/hanging_garden
_RESEARCH = _HERE.parents[1]                           # quant/research (公共层)
_QUANT_DIR = _HERE.parents[2]                      # quant
for p in [str(_QUANT_DIR), str(_RESEARCH), str(_HERE)]:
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
from regime_profiler import load_symbols
from regime_factor_lab import build_regime_frame, CUSTOM

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CORE_FACTORS = ["ema_dist_24_rev", "vol_breakout_20", "reversal_12h",
                "rsi_14", "range_pos_24", "ret_z_24"]


def build_panel(name, data, hold=3):
    rows = []
    for sym, df in data.items():
        try:
            f = CUSTOM[name](df) if name in CUSTOM else extract_factor_series(name, sym, df)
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
    p["date"] = p["ts"].dt.normalize()
    return p


def factor_sign(panel, min_cross=5):
    """用全样本截面 IC 符号决定因子方向 (高因子值做多 or 做空)。

    必须做: 否则 IC 为负的因子 (如 vol_breakout_20) 方向会搞反。
    """
    ics = []
    for ts, g in panel.groupby("ts"):
        gg = g.dropna(subset=["fwd"])
        if len(gg) < min_cross:
            continue
        ic = gg["factor"].corr(gg["fwd"], method="spearman")
        if np.isfinite(ic):
            ics.append(ic)
    if not ics:
        return 1.0
    return 1.0 if float(np.mean(ics)) > 0 else -1.0


def build_combo_panel(names, data, hold=3):
    """多因子组合面板: 各因子截面 rank 标准化 → 方向对齐 → 等权平均。

    方向对齐很关键: vol_breakout_20 的 IC 为负, 若不对齐会把信号做反。
    """
    parts = []
    for nm in names:
        p = build_panel(nm, data, hold)
        if p.empty:
            continue
        sg = factor_sign(p)
        p = p.copy()
        p["rk"] = (p.groupby("ts")["factor"].rank(pct=True) * sg + 1.0) / 2.0
        parts.append(p[["ts", "symbol", "fwd", "rk"]].rename(columns={"rk": f"rk_{nm}"}))
    if not parts:
        return pd.DataFrame()
    m = parts[0]
    for p in parts[1:]:
        m = m.merge(p.drop(columns=["fwd"]), on=["ts", "symbol"], how="inner")
    rk_cols = [c for c in m.columns if c.startswith("rk_")]
    m["factor"] = m[rk_cols].mean(axis=1)
    m["date"] = m["ts"].dt.normalize()
    return m.dropna(subset=["factor"])


def prepare_ctx(data):
    """预计算 index 映射与量能均线 (跨因子/跨 δ 复用, 避免重复扫描)"""
    idx_map, vol_ma = {}, {}
    for sym, df in data.items():
        df2 = df.copy()
        df2["ts"] = pd.to_datetime(df2["ts"])
        idx_map[sym] = {t: i for i, t in enumerate(df2["ts"])}
        vol_ma[sym] = df2["volume"].rolling(20, min_periods=5).mean().values
    return idx_map, vol_ma


def simulate(name, panel, data, idx_map, vol_ma, hold=3, delta_bp=10.0, max_wait=2,
             fee_bp=0.3, min_vol_ratio=0.0, entry_mode="market",
             taker_bp=0.9, exit_fee_bp=0.3, ls_mode=False, legs=5, max_symbols=0,
             target_regime="震荡反抽", target_gate="OFF"):
    """panel: 已 merge regime/gate 的因子面板 (预计算, 供 δ 扫描复用)

    entry_mode:
      - 'market': 以信号 bar 的下一 bar 开盘价成交 (taker 费率, 无逆向选择)
      - 'limit' : 在 close±δ 挂单 (maker 费率, 但存在逆向选择)
    """
    if panel is None or panel.empty:
        return None
    panel = panel[(panel["regime"] == target_regime) & (panel["gate"] == target_gate)]
    if panel.empty:
        return None
    sign = factor_sign(panel)
    panel = panel.copy()
    panel["rk"] = panel.groupby("ts")["factor"].rank(pct=True)
    sig = panel[(panel["rk"] >= 0.8) | (panel["rk"] <= 0.2)].copy()
    if sig.empty:
        return None
    if ls_mode:
        # 每 ts 每腿最多 legs 个标的 (对齐生产: 5 标的 x 2 方向 = 10 仓位)
        parts = []
        for ts, g in sig.groupby("ts"):
            g = g.sort_values("rk", ascending=False)
            parts.append(g.head(legs))
            parts.append(g.tail(legs))
        sig = pd.concat(parts).drop_duplicates(subset=["ts", "symbol"])
    elif max_symbols and max_symbols > 0:
        # 每 ts 只保留信号最强的 max_symbols 个 (rk 偏离 0.5 最远 = 信号最强)
        sig = sig.copy()
        sig["dev"] = (sig["rk"] - 0.5).abs()
        sig = (sig.sort_values("dev", ascending=False)
               .groupby("ts").head(max_symbols).drop(columns=["dev"]))
    sig["dir"] = np.where(sig["rk"] >= 0.8, 1, -1) * sign

    delta = delta_bp / 1e4
    fee = fee_bp / 1e4
    exit_fee = exit_fee_bp / 1e4
    entry_taker = taker_bp / 1e4
    rets, filled_flags, delays = [], [], []
    ideal_all, ideal_filled = [], []
    detail = []          # (ts, dir, ret) — LS 聚合用
    for row in sig.itertuples():
        sym, ts, d = row.symbol, row.ts, row.dir
        i = idx_map.get(sym, {}).get(ts)
        if i is None:
            continue
        df = data[sym]
        n = len(df)
        ref = float(df["close"].iloc[i])
        if not np.isfinite(ref) or ref <= 0:
            continue
        # 信号自身的"理想收益" (以 close 入场, 持 hold bar) — 用于量化逆向选择
        ex_ideal = min(i + hold, n - 1)
        ideal_r = (float(df["close"].iloc[ex_ideal]) / ref - 1.0) * d
        ideal_all.append(ideal_r)
        if entry_mode == "market":
            j0 = i + 1
            if j0 >= n:
                continue
            entry_p = float(df["open"].iloc[j0])
            if not np.isfinite(entry_p) or entry_p <= 0:
                continue
            fill_i, entry_fee = j0, entry_taker
        else:
            limit = ref * (1 - delta) if d == 1 else ref * (1 + delta)
            filled, fill_i = None, None
            for k in range(1, max_wait + 1):
                j = i + k
                if j >= n:
                    break
                if min_vol_ratio > 0:
                    vma = vol_ma[sym][j]
                    if np.isfinite(vma) and vma > 0 and df["volume"].iloc[j] / vma < min_vol_ratio:
                        continue
                if d == 1 and df["low"].iloc[j] <= limit:
                    filled, fill_i = True, j
                    break
                if d == -1 and df["high"].iloc[j] >= limit:
                    filled, fill_i = True, j
                    break
            if not filled:
                rets.append(0.0)
                filled_flags.append(0)
                detail.append((ts, d, 0.0))
                continue
            entry_p, entry_fee = limit, fee
        ex = min(fill_i + hold, n - 1)
        exit_p = float(df["close"].iloc[ex])
        r = (exit_p / entry_p - 1.0) * d - entry_fee - exit_fee
        rets.append(r)
        filled_flags.append(1)
        delays.append(fill_i - i)
        ideal_filled.append(ideal_r)
        detail.append((ts, d, r))

    if ls_mode and detail:
        dfd = pd.DataFrame(detail, columns=["ts", "dir", "ret"])
        per_ts = []
        for ts, g in dfd.groupby("ts"):
            lr = g.loc[g["dir"] > 0, "ret"]
            sr = g.loc[g["dir"] < 0, "ret"]
            if len(lr) and len(sr):
                per_ts.append((float(lr.mean()) + float(sr.mean())) / 2.0)
            elif len(lr):
                per_ts.append(float(lr.mean()) / 2.0)
            elif len(sr):
                per_ts.append(float(sr.mean()) / 2.0)
        arr = np.array([x for x in per_ts if np.isfinite(x)])
        if len(arr) == 0:
            return None
        return {
            "factor": name, "n_sig": len(arr), "fill_rate": 1.0,
            "filled_net_bp": float(arr.mean()) * 1e4,
            "all_net_bp": float(arr.mean()) * 1e4,
            "cum_bp": float(arr.sum()) * 1e4,
            "avg_delay": np.nan,
            "ideal_all_bp": float(arr.mean()) * 1e4,
            "ideal_filled_bp": float(arr.mean()) * 1e4,
            "std_bp": float(arr.std()) * 1e4,
        }
    rets = np.array(rets)
    ff = np.array(filled_flags)
    if len(rets) == 0:
        return None
    fr = float(ff.mean())
    f_ret = float(rets[ff == 1].mean()) if ff.sum() else np.nan
    a_ret = float(rets.mean())
    # ts 级组合收益 (等权) — 用于与 LS 同口径比较 Sharpe
    ts_std = np.nan
    if detail:
        ts_ret = pd.DataFrame(detail, columns=["ts", "dir", "ret"]).groupby("ts")["ret"].mean()
        ts_std = float(ts_ret.std()) * 1e4
    return {
        "factor": name, "n_sig": len(rets), "fill_rate": fr,
        "filled_net_bp": f_ret * 1e4, "all_net_bp": a_ret * 1e4,
        "cum_bp": float(rets.sum()) * 1e4,
        "avg_delay": float(np.mean(delays)) if delays else np.nan,
        "ideal_all_bp": float(np.mean(ideal_all)) * 1e4 if ideal_all else np.nan,
        "ideal_filled_bp": (float(np.mean(ideal_filled)) * 1e4
                            if ideal_filled else np.nan),
        "std_bp": ts_std,
    }


def main():
    ap = argparse.ArgumentParser(description="挂单执行模拟")
    ap.add_argument("--db", type=str, default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--factor", type=str, default=None)
    ap.add_argument("--factors", type=str, default=None, help="逗号分隔多因子")
    ap.add_argument("--scan", action="store_true", help="δ 参数扫描")
    ap.add_argument("--delta-bp", type=float, default=10.0, help="挂单距离 (bp)")
    ap.add_argument("--max-wait", type=int, default=2, help="挂单有效期 (bar)")
    ap.add_argument("--hold", type=int, default=3, help="成交后持有 bar 数")
    ap.add_argument("--fee-bp", type=float, default=0.3, help="挂单费率 (maker)")
    ap.add_argument("--entry-mode", type=str, default="market",
                    choices=["market", "limit"],
                    help="入场方式: market=次 bar 开盘市价成交 (taker, 无逆向选择); "
                         "limit=挂单 (maker 但有逆向选择 -17bp)")
    ap.add_argument("--taker-bp", type=float, default=0.9, help="市价入场费率 (XYZ taker)")
    ap.add_argument("--exit-fee-bp", type=float, default=0.3, help="出场费率 (挂单 maker)")
    ap.add_argument("--min-vol-ratio", type=float, default=0.0,
                    help="成交所需最低量比 (0=不限制; 0.3 模拟流动性约束)")
    ap.add_argument("--ls", action="store_true",
                    help="LS 组合模式: 每 ts 做多 rk 最高 legs 个 + 做空最低 legs 个, "
                         "每腿 50% 资金, 组合收益 = (多头均值 + 空头均值) / 2")
    ap.add_argument("--legs", type=int, default=5,
                    help="LS 模式下每腿标的数 (对齐生产 5 标的 × 2 = 10 仓位)")
    ap.add_argument("--max-symbols", type=int, default=0,
                    help="每 ts 最多持有标的数 (非 LS 模式; 0=不限。生产约束=5)")
    ap.add_argument("--combo", type=str, default=None,
                    help="多因子组合 (逗号分隔), 如 "
                         "ema_dist_24_rev,reversal_12h,vol_breakout_20")
    ap.add_argument("--target-regime", type=str, default="震荡反抽")
    ap.add_argument("--target-gate", type=str, default="OFF")
    ap.add_argument("--min-bars", type=int, default=2000)
    args = ap.parse_args()

    db = Path(args.db)
    db_path = find_available_db(str(db))
    print("🔬 Maker Execution Sim — 挂单执行模拟")
    print(f"  数据源: {db_path}")
    print(f"  目标窗口: [{args.target_regime}] × Gate [{args.target_gate}]")
    print(f"  参数: δ={args.delta_bp}bp  wait={args.max_wait}bar  hold={args.hold}bar  "
          f"fee={args.fee_bp}bp/边  量比门槛={args.min_vol_ratio}")

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, args.min_bars)
    finally:
        conn.close()
    print(f"  标的池: {len(syms)} 个")

    regime_df = build_regime_frame(db_path, args.min_bars)
    data = load_universe_data(db_path, syms)
    from regime_factor_lab import load_breadth_state
    gate_df, _ = load_breadth_state(db_path, list(regime_df.index))
    print(f"  有效标的: {len(data)} | 工作日: {len(regime_df)}\n")

    if args.factors:
        names = [s.strip() for s in args.factors.split(",") if s.strip()]
    elif args.factor:
        names = [args.factor]
    else:
        names = CORE_FACTORS

    idx_map, vol_ma = prepare_ctx(data)
    panels = {}
    if args.combo:
        cnames = [s.strip() for s in args.combo.split(",") if s.strip()]
        pn = build_combo_panel(cnames, data, args.hold)
        if not pn.empty:
            pn = pn.merge(regime_df, left_on="date", right_index=True, how="left")
            pn = pn.merge(gate_df, on="date", how="left")
            panels["COMBO(" + "+".join(cnames) + ")"] = pn
        print(f"  组合模式: {len(cnames)} 个因子 → {len(panels)} 个面板\n")
    else:
        for nm in names:
            pn = build_panel(nm, data, args.hold)
            if pn.empty:
                continue
            pn = pn.merge(regime_df, left_on="date", right_index=True, how="left")
            pn = pn.merge(gate_df, on="date", how="left")
            panels[nm] = pn
        print(f"  已预计算因子面板: {len(panels)}/{len(names)} 个\n")

    if args.scan:
        deltas = [0, 5, 10, 15, 20, 30]
        print("=" * 104)
        print(f"δ 参数扫描 (每个 δ 下所有因子汇总)")
        print("=" * 104)
        print(f"  {'δ(bp)':>7} {'信号数':>7} {'成交率':>8} {'成交单净bp':>11} "
              f"{'全信号净bp':>11} {'累计净bp':>12} {'平均等待':>9}")
        print("  " + "-" * 92)
        for dl in deltas:
            tot_ret, tot_fill, tot_n, delays = 0.0, 0, 0, []
            f_rets = []
            for nm in panels:
                r = simulate(nm, panels[nm], data, idx_map, vol_ma, args.hold, dl,
                             args.max_wait, args.fee_bp, args.min_vol_ratio,
                             "limit", args.taker_bp, args.exit_fee_bp,
                             args.ls, args.legs, args.max_symbols,
                             args.target_regime, args.target_gate)
                if not r:
                    continue
                tot_n += r["n_sig"]
                tot_fill += r["fill_rate"] * r["n_sig"]
                tot_ret += r["cum_bp"]          # cum_bp 已是该因子所有信号的累计 bp
                if np.isfinite(r["filled_net_bp"]):
                    f_rets.append(r["filled_net_bp"])
            if tot_n == 0:
                continue
            fr = tot_fill / tot_n
            allbp = tot_ret / tot_n             # 全信号平均 bp (未成交记 0)
            print(f"  {dl:>7.0f} {tot_n:>7} {fr:>7.1%} "
                  f"{np.mean(f_rets) if f_rets else np.nan:>+11.1f} "
                  f"{allbp:>+11.1f} {tot_ret:>+12.0f} {'—':>9}")
        print("\n  说明: δ=0 即市价成交(退化为 taker 口径); δ 越大挂得越远, "
              "成交率降但入场价优势大。")
        print("  『全信号净bp』= 含未成交(记0)的平均, 是与前面理论值对比的关键口径。")
        return

    print("=" * 104)
    print(f"挂单模拟结果 (δ={args.delta_bp}bp, wait={args.max_wait}, "
          f"fee={args.fee_bp}bp/边, 量比门槛={args.min_vol_ratio})")
    print("=" * 104)
    if args.ls:
        print(f"  {'因子':<20} {'组合期数':>9} {'组合净bp':>10} {'波动bp':>9} "
              f"{'Sharpe(ts)':>11} {'年化Sharpe':>11}")
        print("  " + "-" * 78)
    else:
        print(f"  {'因子':<20} {'信号数':>7} {'成交率':>7} {'理想bp':>8} {'逆向选择':>9} "
              f"{'净bp':>8} {'波动bp':>8} {'年化Sharpe':>11} {'等待':>6}")
        print("  " + "-" * 96)
    results = []
    for nm in panels:
        r = simulate(nm, panels[nm], data, idx_map, vol_ma, args.hold, args.delta_bp,
                     args.max_wait, args.fee_bp, args.min_vol_ratio,
                     args.entry_mode, args.taker_bp, args.exit_fee_bp,
                     args.ls, args.legs, args.max_symbols,
                     args.target_regime, args.target_gate)
        if not r:
            print(f"  {nm:<20} 无样本")
            continue
        results.append(r)
        if args.ls:
            sd = r.get("std_bp", np.nan)
            sh = (r["filled_net_bp"] / sd) if (np.isfinite(sd) and sd > 0) else np.nan
            print(f"  {nm:<20} {r['n_sig']:>9} {r['filled_net_bp']:>+10.2f} "
                  f"{sd:>9.1f} {sh:>11.3f} {sh * np.sqrt(8 * 252):>11.2f}")
        else:
            adv = r['ideal_filled_bp'] - r['ideal_all_bp']
            sd = r.get("std_bp", np.nan)
            sh = (r["filled_net_bp"] / sd) if (np.isfinite(sd) and sd > 0) else np.nan
            print(f"  {nm:<20} {r['n_sig']:>7} {r['fill_rate']:>6.1%} "
                  f"{r['ideal_all_bp']:>+8.1f} {adv:>+9.1f} "
                  f"{r['filled_net_bp']:>+8.1f} {sd:>8.1f} "
                  f"{sh * np.sqrt(8 * 252):>11.2f} {r['avg_delay']:>5.2f}b")
    if results:
        n = sum(r["n_sig"] for r in results)
        tot_cum = sum(r["cum_bp"] for r in results)
        print("  " + "-" * 108)
        print(f"  {'合计':<20} {n:>7} "
              f"{sum(r['fill_rate']*r['n_sig'] for r in results)/n:>6.1%} "
              f"{np.mean([r['ideal_all_bp'] for r in results]):>+8.1f} "
              f"{np.mean([r['ideal_filled_bp'] for r in results]):>+10.1f} "
              f"{np.mean([r['ideal_filled_bp']-r['ideal_all_bp'] for r in results]):>+9.1f} "
              f"{np.mean([r['filled_net_bp'] for r in results]):>+11.1f} "
              f"{tot_cum/n:>+11.1f} {'—':>6}")


if __name__ == "__main__":
    main()
