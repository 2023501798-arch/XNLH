#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Regime Factor Lab — 状态条件因子检验器 (后备因子研究 Step 1)
=============================================================
定位: `quant/research/` 沙盒工具。检验"候选因子在目标市场状态下是否有效",
      为后备因子 (Standby Factor) 筛选提供依据。

背景 (来自 Gate 0 失效画像):
  - dual_mode_1h 在"震荡反抽 × Gate OFF"的 129 天里净亏 -13.7 bp/笔;
  - Breadth Gate 对震荡反抽覆盖率仅 7.9%, 帮不上忙;
  - 因此后备因子的目标窗口 = 震荡反抽且 Gate OFF 的日子。

评价标准 (与项目四道门禁同口径):
  1. 全样本时序 Rank IC / IC_IR  —— 对照基准 (Gate 1 口径)
  2. 目标窗口 (震荡反抽 × Gate OFF) 的 IC / IC_IR / 扣费收益
  3. 分状态明细 —— 看因子是否只在特定状态下有效 (条件因子)

⚠️ 口径声明 (重要):
  状态标签由"当日全天"数据事后计算, 用于**条件分析**是合法的;
  但若未来要实盘, 必须另建**无前视状态判定器** (用前一日/盘中已知数据)。
  本工具结论 = "该状态下因子是否有效", 不等于"可直接实盘择时"。

只读 alpha_os.db (mode=ro)。

用法:
  python quant/research/regime_factor_lab.py
  python quant/research/regime_factor_lab.py --factors rsi_14,reversal_12h --report quant/reports/regime_factor_scan.md
  python quant/research/regime_factor_lab.py --target-regime 震荡反抽 --target-gate OFF
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent            # quant/research/lindongbao
_RESEARCH = _HERE.parents[1]                           # quant/research (公共层)
_QUANT_DIR = _HERE.parents[2]                      # quant
_PROJECT_DIR = _HERE.parents[3]                    # 工作区根
for p in [str(_PROJECT_DIR), str(_QUANT_DIR), str(_RESEARCH), str(_HERE)]:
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

from factor_lab import (
    find_available_db, load_universe_data, extract_factor_series,
    calc_spearman_rank_corr,
)
from regime_profiler import label_regime, load_breadth_state, load_symbols

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 候选因子: 内置 (factor_lab) + 沙盒自定义均值回归类
BUILTIN = ["rsi_14", "reversal_12h", "vol_breakout_20", "momentum_24h",
           "momentum_72h", "macd_hist", "vol_surge_24"]

# 自定义反转/震荡类因子 (有明确机制假设: 偏离均值→回归)
CUSTOM = {
    # 24h 区间位置反向: 价格在 24h 高低区间的相对位置, 高位做空低位做多
    "range_pos_24": lambda df: -((df["close"] - df["low"].rolling(24).min()) /
                                 (df["high"].rolling(24).max() - df["low"].rolling(24).min() + 1e-12)),
    # 距 EMA24 偏离度反向: 偏离越大越回归
    "ema_dist_24_rev": lambda df: -(df["close"] - df["close"].ewm(span=24, adjust=False).mean()) /
                                   (df["close"].ewm(span=24, adjust=False).mean() + 1e-12),
    # 收益 Z-score 反向: 短期异常收益回归
    "ret_z_24": lambda df: -(df["close"].pct_change() -
                             df["close"].pct_change().rolling(24).mean()) /
                            (df["close"].pct_change().rolling(24).std() + 1e-12),
    # 上下影线净差反向: 上影线长→卖压→做空
    "wick_net_12": lambda df: ((df[["open", "close"]].min(axis=1) - df["low"]) -
                               (df["high"] - df[["open", "close"]].max(axis=1))).rolling(12).mean() /
                              (df["close"] + 1e-12),
    # 成交量加权反转: 放量下跌后回归 (放量代表情绪极端)
    "vol_weighted_rev_12": lambda df: -(df["close"].pct_change(12) *
                                        (df["volume"] / (df["volume"].rolling(12).mean() + 1e-12))),
}


def build_regime_frame(db_path, min_bars=2000):
    """构建市场状态序列 (复刻 regime_profiler 口径: 全市场等权日线)"""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, min_bars)
        frames = []
        for sym in syms:
            df = pd.read_sql(
                "SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts",
                conn, params=[sym])
            if df.empty:
                continue
            df["dt"] = pd.to_datetime(df["ts"])
            df = df[df["dt"].dt.dayofweek < 5]         # 排除周末 (生产不交易, 防僵尸bar污染)
            df["date"] = df["dt"].dt.date
            g = df.groupby("date")
            day = pd.DataFrame({
                "open": g["open"].first(), "close": g["close"].last(),
                "high": g["high"].max(), "low": g["low"].min(),
                "n": g["close"].size(),
            })
            day = day[day["n"] >= 6]
            day["disp"] = (day["close"] - day["open"]) / (day["open"] + 1e-12)
            day["amp"] = (day["high"] - day["low"]) / (day["open"] + 1e-12)
            day["er"] = day["disp"].abs() / (day["amp"] + 1e-12)
            frames.append(day[["disp", "er"]])
    finally:
        conn.close()
    allm = pd.concat(frames)
    mkt = allm.groupby(level=0).mean()
    mkt.index = pd.to_datetime(mkt.index)
    mkt["regime"] = [label_regime(r.er, r.disp) for r in mkt.itertuples()]
    return mkt[["regime"]]


def ts_ic_series(panel, min_cross=5):
    """逐 ts 的截面 Rank IC 序列"""
    recs = []
    for ts, g in panel.groupby("ts"):
        if len(g) < min_cross:
            continue
        ic = calc_spearman_rank_corr(g["factor"], g["fwd"], min_cross)
        if np.isfinite(ic):
            recs.append({"ts": ts, "ic": ic})
    return pd.DataFrame(recs)


def eval_factor(name, data, regime_df, gate_df, h,
                target_regime="震荡反抽", target_gate="OFF", min_cross=5,
                fee=0.00039):
    """返回 {full: {...}, by_state: {...}, by_state_gate: {...}, ls...}

    LS 方向由**非目标期**的 IC 符号决定 (避免在目标窗口上定向 = 未来函数)。
    fee: 单边总成本 (手续费+滑点)。
      - XYZ- 标的 (Hyperliquid HIP-3): taker 0.9bp + 滑点 ~3bp = 3.9bp
      - Binance 传统资产: taker 5bp + 滑点 3bp = 8bp
    """
    rows = []
    for sym, df in data.items():
        try:
            if name in CUSTOM:
                f = CUSTOM[name](df)
            else:
                f = extract_factor_series(name, sym, df)
        except Exception:
            continue
        if f is None or f.isna().all():
            continue
        fwd = df["close"].shift(-h) / df["close"] - 1.0
        rows.append(pd.DataFrame({
            "ts": pd.to_datetime(df["ts"]), "symbol": sym,
            "factor": f.values, "fwd": fwd.values}))
    if not rows:
        return None
    panel = pd.concat(rows, ignore_index=True).dropna(subset=["factor", "fwd"])
    if panel.empty:
        return None
    # 排除周末 (生产不交易周末; 周末是低流动性价格漂移, 会污染因子评估)
    panel = panel[panel["ts"].dt.dayofweek < 5]
    if panel.empty:
        return None
    panel["date"] = panel["ts"].dt.normalize()

    ic = ts_ic_series(panel, min_cross)
    if ic.empty:
        return None
    ic["date"] = ic["ts"].dt.normalize()
    ic = ic.merge(regime_df, left_on="date", right_index=True, how="left")
    ic = ic.merge(gate_df, on="date", how="left")

    def stat(sub):
        if len(sub) < 20:
            return None
        m, s = float(sub["ic"].mean()), float(sub["ic"].std())
        return {"n": len(sub), "ic": m, "icir": m / (s + 1e-12),
                "t": m / (s + 1e-12) * np.sqrt(len(sub)),
                "win": float((sub["ic"] > 0).mean())}

    out = {"full": stat(ic), "by_state": {}, "by_state_gate": {}}
    for reg, sub in ic.groupby("regime"):
        st = stat(sub)
        if st:
            out["by_state"][reg] = st
    for (reg, gate), sub in ic.groupby(["regime", "gate"]):
        st = stat(sub)
        if st:
            out["by_state_gate"][(reg, gate)] = st

    # 经济收益: 逐日分层多空 (Q5-Q1), 方向由非目标期 IC 决定, 扣双边成本
    panel = panel.merge(regime_df, left_on="date", right_index=True, how="left")
    panel = panel.merge(gate_df, on="date", how="left")
    tgt_mask = (ic["regime"] == target_regime) & (ic["gate"] == target_gate)
    other = ic[~tgt_mask]
    ls_sign = 1.0 if (len(other) >= 20 and other["ic"].mean() > 0) else -1.0
    out["ls_sign"] = ls_sign
    ls_rows = []
    prev_top, prev_bot = None, None
    for ts, g in panel.groupby("ts"):
        if len(g) < min_cross:
            continue
        r = g["factor"].rank(pct=True)
        top, bot = g["fwd"][r >= 0.8], g["fwd"][r <= 0.2]
        if len(top) == 0 or len(bot) == 0:
            continue
        cur_top = set(g.loc[r >= 0.8, "symbol"])
        cur_bot = set(g.loc[r <= 0.2, "symbol"])
        if prev_top is None:
            turn = 2.0
        else:
            ut, ub = cur_top | prev_top, cur_bot | prev_bot
            turn = ((1 - len(cur_top & prev_top) / len(ut) if ut else 1.0) +
                    (1 - len(cur_bot & prev_bot) / len(ub) if ub else 1.0))
        prev_top, prev_bot = cur_top, cur_bot
        ls_rows.append({"ts": ts, "date": ts.normalize(),
                        "ret": ls_sign * float(top.mean() - bot.mean()),
                        "turn": turn})
    if ls_rows:
        lsd = pd.DataFrame(ls_rows)
        lsd = lsd.merge(regime_df, left_on="date", right_index=True, how="left")
        lsd = lsd.merge(gate_df, on="date", how="left")
        # 成本按实际换手计提: 成本 = 双边换手 × 单边费率
        lsd["net"] = lsd["ret"] - lsd["turn"] * fee
        out["ls"] = {
            "full_net_bp": float(lsd["net"].mean()) * 1e4,
            "full_turn": float(lsd["turn"].mean()),
            "n": len(lsd),
        }
        by = {}
        for (reg, gate), sub in lsd.groupby(["regime", "gate"]):
            by[(reg, gate)] = {"net_bp": float(sub["net"].mean()) * 1e4,
                               "turn": float(sub["turn"].mean()),
                               "n": len(sub)}
        out["ls_by_state_gate"] = by
    return out


def main():
    ap = argparse.ArgumentParser(description="状态条件因子检验器")
    ap.add_argument("--db", type=str, default=None)
    ap.add_argument("--factors", type=str, default=None,
                    help="逗号分隔; 默认内置+自定义全部")
    ap.add_argument("--horizon", type=int, default=3)
    ap.add_argument("--min-bars", type=int, default=2000)
    ap.add_argument("--target-regime", type=str, default="震荡反抽")
    ap.add_argument("--target-gate", type=str, default="OFF")
    ap.add_argument("--order-type", type=str, default="maker",
                    choices=["maker", "taker"],
                    help="下单方式: maker=挂单 (后备因子不争时间, 费率万0.3, "
                         "但需承担逆向选择); taker=吃单 (费率万0.9 + 滑点~3bp)")
    ap.add_argument("--fee-bp", type=float, default=None,
                    help="单边总成本 (bp), 覆盖 order-type 默认值。"
                         "maker 默认 0.3; taker 默认 3.9")
    ap.add_argument("--report", type=str, default=None)
    args = ap.parse_args()

    fee_bp = args.fee_bp if args.fee_bp is not None else (
        0.3 if args.order_type == "maker" else 3.9)
    db_path = find_available_db(args.db)
    print("🔬 XNLH Regime Factor Lab — 状态条件因子检验")
    print(f"  数据源: {db_path}")
    print(f"  前向周期: h={args.horizon}")
    print(f"  目标窗口: [{args.target_regime}] × Gate [{args.target_gate}]")
    print(f"  下单方式: {args.order_type}  (单边成本 {fee_bp} bp)")

    if args.factors:
        names = [s.strip() for s in args.factors.split(",") if s.strip()]
    else:
        names = BUILTIN + list(CUSTOM.keys())

    print("\n[1/3] 构建市场状态序列 ...")
    regime_df = build_regime_frame(db_path, args.min_bars)
    print(f"  状态分布: {dict(regime_df['regime'].value_counts())}")

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, args.min_bars)
    finally:
        conn.close()
    print(f"  标的池: {len(syms)} 个")

    print("[2/3] 加载行情 ...")
    data = load_universe_data(db_path, syms)
    print(f"  有效: {len(data)} 只")

    print("[3/3] 加载 Breadth Gate 状态 ...")
    gate_df, cycles = load_breadth_state(db_path, list(regime_df.index))
    print(f"  门禁轮次: {len(cycles)}, ON 占比 "
          f"{(gate_df['gate'] == 'ON').mean():.1%}")

    # --- 逐因子评估 ---
    print("\n" + "=" * 100)
    print(f"候选因子在目标窗口 [{args.target_regime} × Gate {args.target_gate}] 的表现")
    print("=" * 100)
    print(f"  {'因子':<20} {'全样本IC':>9} {'全ICIR':>8} {'全t':>7} | "
          f"{'目标IC':>9} {'目标ICIR':>9} {'目标t':>7} {'样本':>6} | {'目标净bp':>9}")
    print("  " + "-" * 96)

    results = {}
    for name in names:
        try:
            r = eval_factor(name, data, regime_df, gate_df, args.horizon,
                            args.target_regime, args.target_gate,
                            fee=fee_bp / 1e4)
        except Exception as e:
            print(f"  {name:<20} 评估失败: {type(e).__name__}: {str(e)[:40]}")
            continue
        if not r or not r["full"]:
            print(f"  {name:<20} 无有效样本")
            continue
        results[name] = r
        tgt = r["by_state_gate"].get((args.target_regime, args.target_gate))
        ls_bp = r.get("ls_by_state_gate", {}).get(
            (args.target_regime, args.target_gate), {}).get("net_bp", np.nan)
        tgt_ic = f"{tgt['ic']:>+9.4f}" if tgt else " " * 9
        tgt_ir = f"{tgt['icir']:>+8.2f}" if tgt else " " * 8
        tgt_t = f"{tgt['t']:>+7.2f}" if tgt else " " * 7
        tgt_n = f"{tgt['n']:>6}" if tgt else " " * 6
        print(f"  {name:<20} {r['full']['ic']:>+9.4f} {r['full']['icir']:>+8.2f} "
              f"{r['full']['t']:>+7.1f} | {tgt_ic} {tgt_ir} {tgt_t} {tgt_n} | "
              f"{ls_bp:>+9.1f}")

    # --- 目标窗口胜出者明细 ---
    print("\n" + "=" * 100)
    print("目标窗口因子排名 (按目标 IC 降序)")
    print("=" * 100)
    rank = []
    for name, r in results.items():
        tgt = r["by_state_gate"].get((args.target_regime, args.target_gate))
        if tgt:
            lss = r.get("ls_by_state_gate", {}).get(
                (args.target_regime, args.target_gate), {})
            rank.append((name, tgt, lss.get("net_bp", np.nan), lss.get("turn", np.nan)))
    rank.sort(key=lambda x: -abs(x[1]["ic"]))
    print(f"  {'因子':<20} {'目标IC':>9} {'ICIR':>8} {'t':>7} {'胜率':>7} "
          f"{'样本':>6} {'换手':>6} {'毛spread':>9} {'净bp':>9} {'Gate1':>6}")
    print("  " + "-" * 96)
    COST_FEE = fee_bp / 1e4
    for name, tgt, bp, turn in rank:
        ok = "✅" if (abs(tgt["ic"]) >= 0.03 and abs(tgt["icir"]) >= 0.50) else "—"
        gross_bp = bp + turn * COST_FEE * 1e4 if np.isfinite(turn) else np.nan
        print(f"  {name:<20} {tgt['ic']:>+9.4f} {tgt['icir']:>+8.2f} {tgt['t']:>+7.2f} "
              f"{tgt['win']:>6.1%} {tgt['n']:>6} {turn:>6.2f} {gross_bp:>+9.1f} "
              f"{bp:>+9.1f} {ok:>6}")

    if args.report:
        p = Path(args.report)
        p.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# 状态条件因子检验报告 (后备因子研究 Step 1)", "",
            f"- **数据源**: `{db_path}`",
            f"- **前向周期**: `h={args.horizon}`",
            f"- **标的池**: `{len(data)}` 只",
            f"- **目标窗口**: `{args.target_regime}` × Gate `{args.target_gate}`",
            f"- **成本口径**: `{args.order_type}` 单边 `{fee_bp}` bp; "
            f"成本 = 双边换手 × 单边费率",
            "",
            "> ⚠️ 状态标签由当日全天数据事后计算, 用于条件分析合法;",
            "> 实盘需另建无前视状态判定器。",
            "",
            "## 因子 × 状态表现", "",
            "| 因子 | 全样本IC | 全ICIR | 全t | 目标IC | 目标ICIR | 目标t | 样本 | 目标净bp |",
            "|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|",
        ]
        for name, r in results.items():
            tgt = r["by_state_gate"].get((args.target_regime, args.target_gate))
            bp = r.get("ls_by_state_gate", {}).get(
                (args.target_regime, args.target_gate), {}).get("net_bp", np.nan)
            if not tgt:
                continue
            lines.append(
                f"| `{name}` | `{r['full']['ic']:+.4f}` | `{r['full']['icir']:+.2f}` | "
                f"`{r['full']['t']:+.1f}` | `{tgt['ic']:+.4f}` | `{tgt['icir']:+.2f}` | "
                f"`{tgt['t']:+.2f}` | `{tgt['n']}` | `{bp:+.1f}` |")
        lines += ["", "## 分状态 IC 明细 (含 Gate 维度)", "",
                  "| 因子 | 状态 | 门禁 | IC | ICIR | t | 样本 |",
                  "|:---|:---|:---:|:---:|:---:|:---:|:---:|"]
        for name, r in results.items():
            for (reg, gate), st in sorted(r["by_state_gate"].items()):
                lines.append(f"| `{name}` | `{reg}` | `{gate}` | `{st['ic']:+.4f}` | "
                             f"`{st['icir']:+.2f}` | `{st['t']:+.2f}` | `{st['n']}` |")
        p.write_text("\n".join(lines), encoding="utf-8")
        print(f"\n📄 报告已导出: {p}")


if __name__ == "__main__":
    main()
