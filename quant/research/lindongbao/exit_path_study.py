#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
exit_path_study.py — 出场侧 MFE/MAE 路径研究 + Plan C 阶梯消融 (ZCode 线方向二)
================================================================================
问题: 全项目研究至今全部在入场侧。Plan C 出场框架 (1.5% 保本锁 / 1.5% 追踪 /
     3% 初始SL / 3h 超时) 的真实经济性没人算过——移动止损"提前截断反弹 vs 减少
     后续损失"的两面性是 HANDOVER_20260910 明确挂起、禁止拍脑袋下结论的悬案。

方法 (四层阶梯消融, 与方向一 select_ablation_study 同方法论):
  1. 官方 SLTPEngine(**DUAL_MODE_V20) 逐标的跑全历史 → 交易记录为真值
     (含逐笔 mae/mfe/exit_type/entry_idx/entry_price)
  2. PLAN_C 复刻模拟 (逐 bar 镜像引擎出场时序: 信号平仓@open → bar内 MFE/MAE
     → 前闭合 bar 抬止损 → 止损(缺口惩罚) → TP → 超时) — 与引擎逐笔对账定保真度
  3. 同一批入场 (entry_idx/方向/初始SL 全部继承引擎), 只换抬止损规则, 跑三个反事实:
       NO_LADDER  只留初始止损 (动态极值±0.3% / 3% 兜底), 永不抬升
       BE_ONLY    浮盈≥1.5% 抬保本锁, 但永不追踪
       TRAIL_ONLY 旧版纯追踪: 从第一根闭合 bar 起就 peak*(1-1.5%) (Plan C 之前的时代)
  4. 差值 = 保本锁的净贡献 / 追踪腿的净贡献 / 全阶梯的净贡献, 分 regime 归因

口径:
  - 主数据: quant/data/alpha_os.db (生产, 截止 2026-09-10 11:00 UTC)
  - 副数据: quant/data/hyperliquid_1h.db (割接后主场, 截止 2026-09-06 15:00 UTC)
  - 信号: build_dual_mode_opening_signal 物理同源 + DUAL_MODE_V20_SIGNAL
  - 成本: 四变体统一公式 net = gross − 费用腿(按出场类型) − 资金费估计
  - 分类: mfe≥2.45% → trailing_lock | 1.45%≤mfe<2.45% → be_lock | 其余 fixed_sl → initial_sl
  - 研究边界: 只读沙盒, 反事实 = what-if 证据, 不构成出场规则变更指令 (铁律适用)
"""
import contextlib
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

from quant.backtest.engine import SLTPEngine
from quant.backtest.presets import DUAL_MODE_V20, DUAL_MODE_V20_SIGNAL
from quant.trading.signal_builder import build_dual_mode_opening_signal
from quant.research.factor_lab import load_universe_data
from quant.research.regime_profiler import load_symbols
from regime_factor_lab import build_regime_frame  # 同目录 (2026-09-13 迁移后)

DBS = {
    "alpha_os": _QUANT_DIR / "data" / "alpha_os.db",
    "hl": _QUANT_DIR / "data" / "hyperliquid_1h.db",
}
MIN_BARS = 2000
VARIANTS = ["PLAN_C", "NO_LADDER", "BE_ONLY", "TRAIL_ONLY"]
REGIMES_ORDER = ["单边急跌", "趋势下行", "趋势上行", "震荡反抽", "窄幅横盘"]


# ---------------------------------------------------------------- replay
def gen_engine_trades(sym, df):
    """官方引擎全历史回放: 返回 (d, trades)"""
    full = df.copy()
    base = sym.replace("USDT", "").replace("XYZ-", "")
    full["symbol"] = base
    try:
        sig = build_dual_mode_opening_signal(base, full, **DUAL_MODE_V20_SIGNAL)
    except Exception:
        return None, []
    if sig is None or len(sig) < 50:
        return None, []
    d = sig.copy()
    d.index = pd.to_datetime(d["ts"])
    engine = SLTPEngine(**DUAL_MODE_V20)
    try:
        stats, trades, eq = engine.run(d, d["signal"], sl_prices=d.get("sl_price"))
    except Exception:
        return d, []
    return d, list(trades)


def sim_exit(d, tr, mode):
    """在同一入场 (entry_idx/entry_price/pos/initial_stop) 上, 按指定抬止损规则模拟出场。
    时序逐 bar 镜像引擎: 信号@open → 前闭合bar抬止损 → 止损(缺口惩罚) → 超时@open"""
    o = d["open"].values
    h = d["high"].values
    l = d["low"].values
    sig = d["signal"].values
    i0 = int(tr["entry_idx"])
    pos = int(tr["direction"])
    entry_p = float(tr["entry_price"])
    init_stop = float(tr["initial_stop"]) if np.isfinite(tr.get("initial_stop", np.nan)) else (
        entry_p * (1 - DUAL_MODE_V20["fixed_sl"]) if pos == 1 else entry_p * (1 + DUAL_MODE_V20["fixed_sl"]))
    stop = init_stop
    peak = h[i0] if pos == 1 else l[i0]          # 首根基线锚定入场 bar (引擎: prev bar 语义)
    be_price = entry_p * (1 + DUAL_MODE_V20["be_buffer"]) if pos == 1 else entry_p * (1 - DUAL_MODE_V20["be_buffer"])
    slip = DUAL_MODE_V20["slippage"]
    stop_slip = slip * DUAL_MODE_V20["stop_slippage_mult"]
    max_hold = 3
    bars_held = 0
    mfe = 0.0
    mae = 0.0
    n = len(d)
    for i in range(i0 + 1, n):
        bars_held += 1
        s_prev = sig[i - 1]
        # Phase A: 信号平仓/反转 @open (最高优先级)
        if s_prev == 0:
            return i, (o[i] * (1 - slip) if pos == 1 else o[i] * (1 + slip)), "signal_exit", bars_held, mfe, mae
        if s_prev == -pos:
            return i, (o[i] * (1 - slip) if pos == 1 else o[i] * (1 + slip)), "signal_reversal", bars_held, mfe, mae
        mfe = max(mfe, (h[i] / entry_p - 1.0) * pos)
        mae = min(mae, (l[i] / entry_p - 1.0) * pos)
        # 抬止损: 用前一根闭合 bar 的极值 (引擎 2a 时序)
        if mode != "NO_LADDER":
            if pos == 1:
                peak = max(peak, h[i - 1])
                peak_pnl = peak / entry_p - 1.0
            else:
                peak = min(peak, l[i - 1])
                peak_pnl = 1.0 - peak / entry_p
            if peak_pnl >= DUAL_MODE_V20["be_threshold"]:
                if mode in ("PLAN_C", "BE_ONLY"):
                    stop = max(stop, be_price) if pos == 1 else min(stop, be_price)
                if mode in ("PLAN_C", "TRAIL_ONLY"):
                    trail = peak * (1 - DUAL_MODE_V20["trailing_sl"]) if pos == 1 else peak * (1 + DUAL_MODE_V20["trailing_sl"])
                    stop = max(stop, trail) if pos == 1 else min(stop, trail)
        # 止损检查 (缺口: 开盘穿价按开盘价+惩罚)
        if pos == 1 and l[i] <= stop:
            exit_p = o[i] * (1 - stop_slip) if o[i] < stop else stop * (1 - stop_slip)
            et = "trailing_sl" if stop > init_stop * 1.0001 else "fixed_sl"
            return i, exit_p, et, bars_held, mfe, mae
        if pos == -1 and h[i] >= stop:
            exit_p = o[i] * (1 + stop_slip) if o[i] > stop else stop * (1 + stop_slip)
            et = "trailing_sl" if stop < init_stop * 0.9999 else "fixed_sl"
            return i, exit_p, et, bars_held, mfe, mae
        # 超时 @open
        if bars_held >= max_hold:
            return i, (o[i] * (1 - slip) if pos == 1 else o[i] * (1 + slip)), "timeout", bars_held, mfe, mae
    i = n - 1
    return i, (o[i] * (1 - slip) if pos == 1 else o[i] * (1 + slip)), "eom", bars_held, mfe, mae


def classify(tr):
    """引擎出场类型 → Plan C 语义分类 (保本锁与真追踪在引擎里同为 trailing_sl)"""
    et, mfe = tr["exit_type"], float(tr.get("mfe", 0.0) or 0.0)
    if et == "trailing_sl":
        return "trailing_lock" if mfe >= 0.0245 else "be_lock"
    if et == "fixed_sl":
        return "initial_sl"
    return et


def net_pct(entry_p, exit_p, pos, exit_type, bars_held):
    """四变体统一成本口径: gross − 双边费 − 滑点腿(按出场类型) − 资金费估计"""
    gross = (exit_p / entry_p - 1.0) * pos  # 出场价已含引擎滑点约定 (止损腿 3x)
    exit_fee = DUAL_MODE_V20["fee_maker"] if exit_type == "take_profit" else DUAL_MODE_V20["fee_taker"]
    fee = DUAL_MODE_V20["fee_taker"] + exit_fee
    funding = DUAL_MODE_V20["funding_rate_per_8h"] * (bars_held / 8.0) * pos
    return gross - fee - funding


# ---------------------------------------------------------------- main
def run_db(db_key):
    db = DBS[db_key]
    import sqlite3
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, MIN_BARS)
    finally:
        conn.close()
    data = load_universe_data(db, syms)
    last_ts = max(pd.to_datetime(df["ts"]).max() for df in data.values())
    print(f"\n{'#' * 100}\n数据集: {db_key} | 标的 {len(data)} 只 | 截止 {last_ts} UTC | 库 mode=ro")

    regime_df = build_regime_frame(db, MIN_BARS)
    regime_by_date = {d.date(): r for d, r in regime_df["regime"].items()}

    rows = []
    n_sym_ok = 0
    for sym, df in data.items():
        d, trades = gen_engine_trades(sym, df)
        if d is None or not trades:
            continue
        n_sym_ok += 1
        for tr in trades:
            i0 = int(tr["entry_idx"])
            if i0 + 1 >= len(d):
                continue
            entry_date = pd.Timestamp(d.index[i0]).date()
            rec = {
                "symbol": sym, "entry_date": entry_date,
                "regime": regime_by_date.get(entry_date, "未知"),
                "pos": int(tr["direction"]), "entry_idx": i0,
                "entry_price": float(tr["entry_price"]),
                "initial_stop": float(tr["initial_stop"]) if np.isfinite(tr.get("initial_stop", np.nan)) else np.nan,
                "eng_exit_type": tr["exit_type"], "cls": classify(tr),
                "eng_exit_idx": int(tr["exit_idx"]), "eng_exit_price": float(tr["exit_price"]),
                "mfe": float(tr.get("mfe", 0.0) or 0.0) * 1e4,
                "mae": float(tr.get("mae", 0.0) or 0.0) * 1e4,
                "bars_held": int(tr.get("bars_held", 0) or 0),
            }
            for v in VARIANTS:
                xi, xp, et, bh, mfe_, mae_ = sim_exit(d, tr, v)
                rec[f"{v}_exit_type"] = et
                rec[f"{v}_exit_idx"] = xi
                rec[f"{v}_exit_price"] = xp
                rec[f"{v}_net"] = net_pct(rec["entry_price"], xp, rec["pos"], et, bh) * 1e4
            rows.append(rec)
    tdf = pd.DataFrame(rows)
    print(f"  有效标的 {n_sym_ok}/{len(data)} | 交易 {len(tdf)} 笔")

    # ── 保真度: PLAN_C 复刻 vs 引擎 (类型 + 出场bar + 价格) ──
    n = max(len(tdf), 1)
    m_type = int((tdf["PLAN_C_exit_type"] == tdf["eng_exit_type"]).sum())
    m_idx = int((tdf["PLAN_C_exit_idx"] == tdf["eng_exit_idx"]).sum())
    m_price = int((np.abs(tdf["PLAN_C_exit_price"] / tdf["eng_exit_price"] - 1.0) < 1e-6).sum())
    print(f"\n【0】PLAN_C 复刻保真度: 出场类型一致 {m_type}/{len(tdf)} ({m_type/n:.1%}) | "
          f"出场bar一致 {m_idx}/{len(tdf)} ({m_idx/n:.1%}) | 价格一致 {m_price}/{len(tdf)} ({m_price/n:.1%})")

    # ── 一、出场类型画像 (引擎真值) ──
    print("\n" + "=" * 100)
    print(f"【一】Plan C 出场类型画像 ({db_key}, 引擎真值, net=统一成本口径 bp/笔)")
    print("=" * 100)
    print(f"  {'类型':<14} {'笔数':>6} {'占比':>6} {'胜率':>6} {'净bp':>8} {'中位bp':>8} "
          f"{'MFE均值':>8} {'MAE均值':>8} {'捕获率':>7}")
    agg_rows = {}
    for cls, g in tdf.groupby("cls"):
        win = (g["PLAN_C_net"] > 0).mean()
        cap = g.loc[g["mfe"] > 50, "PLAN_C_net"] / g.loc[g["mfe"] > 50, "mfe"]
        agg_rows[cls] = {"n": len(g), "wr": win, "net": g["PLAN_C_net"].mean(),
                         "med": g["PLAN_C_net"].median(),
                         "mfe": g["mfe"].mean(), "mae": g["mae"].mean(),
                         "cap": cap.mean() if len(cap) else np.nan}
        print(f"  {cls:<14} {len(g):>6} {len(g)/len(tdf):>6.1%} {win:>6.1%} "
              f"{g['PLAN_C_net'].mean():>+8.1f} {g['PLAN_C_net'].median():>+8.1f} "
              f"{g['mfe'].mean():>8.1f} {g['mae'].mean():>8.1f} "
              f"{(cap.mean() if len(cap) else float('nan')):>7.2f}")
    all_cap = tdf.loc[tdf["mfe"] > 50, "PLAN_C_net"] / tdf.loc[tdf["mfe"] > 50, "mfe"]
    print(f"  {'合计':<14} {len(tdf):>6} {'':>6} {(tdf['PLAN_C_net']>0).mean():>6.1%} "
          f"{tdf['PLAN_C_net'].mean():>+8.1f} {tdf['PLAN_C_net'].median():>+8.1f} "
          f"{tdf['mfe'].mean():>8.1f} {tdf['mae'].mean():>8.1f} {all_cap.mean():>7.2f}")

    # ── 二、阶梯消融 (同一批入场, 只换抬止损规则) ──
    print("\n" + "=" * 100)
    print("【二】阶梯消融 — 同入场只换出场规则 (net bp/笔)")
    print("=" * 100)
    print(f"  {'变体':<12} {'净bp/笔':>9} {'胜率':>7} {'中位':>8} {'P90':>8} {'总和bp':>10} {'超时占比':>8}")
    var_stats = {}
    for v in VARIANTS:
        s = tdf[f"{v}_net"]
        # 等权日均值曲线 MDD (日求和会因当日笔数多而失真, 用均值口径)
        daily = tdf.assign(d=tdf["entry_date"]).groupby("d")[f"{v}_net"].mean()
        eq = pd.Series(np.insert((1 + daily / 1e4).cumprod().to_numpy(), 0, 1.0))  # [R07]
        mdd = float((eq / eq.cummax() - 1).min())
        var_stats[v] = {"mean": s.mean(), "wr": (s > 0).mean(), "sum": s.sum(),
                        "mdd": mdd, "to": (tdf[f"{v}_exit_type"] == "timeout").mean()}
        print(f"  {v:<12} {s.mean():>+9.1f} {(s>0).mean():>7.1%} {s.median():>+8.1f} "
              f"{s.quantile(0.9):>+8.1f} {s.sum():>+10.0f} "
              f"{(tdf[f'{v}_exit_type']=='timeout').mean():>8.1%}  日曲线MDD {mdd:.1%}")
    print(f"\n  ── 阶梯差值 (期均/笔均 bp) ──")
    print(f"  全阶梯 (PLAN_C − NO_LADDER): {var_stats['PLAN_C']['mean'] - var_stats['NO_LADDER']['mean']:+.1f} bp/笔"
          f" | 总和差 {var_stats['PLAN_C']['sum'] - var_stats['NO_LADDER']['sum']:+.0f} bp")
    print(f"  保本锁贡献 (BE_ONLY − NO_LADDER): {var_stats['BE_ONLY']['mean'] - var_stats['NO_LADDER']['mean']:+.1f} bp/笔")
    print(f"  追踪腿贡献 (PLAN_C − BE_ONLY):    {var_stats['PLAN_C']['mean'] - var_stats['BE_ONLY']['mean']:+.1f} bp/笔")
    print(f"  旧版对照   (PLAN_C − TRAIL_ONLY): {var_stats['PLAN_C']['mean'] - var_stats['TRAIL_ONLY']['mean']:+.1f} bp/笔"
          f" | TRAIL_ONLY − NO_LADDER: {var_stats['TRAIL_ONLY']['mean'] - var_stats['NO_LADDER']['mean']:+.1f} bp/笔")

    # ── 三、分 regime 归因 ──
    print("\n" + "=" * 100)
    print("【三】分 regime 归因 (净 bp/笔)")
    print("=" * 100)
    hdr = f"  {'状态':<8} {'笔数':>6} " + " ".join(f"{v:>10}" for v in VARIANTS) + f" {'全阶梯差':>9}"
    print(hdr)
    reg_lines = []
    for rg in REGIMES_ORDER + ["未知"]:
        g = tdf[tdf["regime"] == rg]
        if not len(g):
            continue
        means = {v: g[f"{v}_net"].mean() for v in VARIANTS}
        diff = means["PLAN_C"] - means["NO_LADDER"]
        print(f"  {rg:<8} {len(g):>6} " + " ".join(f"{means[v]:>+10.1f}" for v in VARIANTS) + f" {diff:>+9.1f}")
        reg_lines.append((rg, len(g), means, diff))

    # ── 四、两面性证据 ──
    print("\n" + "=" * 100)
    print("【四】两面性定量 (保本锁救了谁 / 追踪腿放弃了多少 / 超时埋没多少)")
    print("=" * 100)
    be = tdf[tdf["cls"] == "be_lock"]
    if len(be):
        rescued = be[be["NO_LADDER_net"] < 0]
        print(f"  保本锁出场 {len(be)} 笔: 若无阶梯(只留初始SL) 这些笔净均 "
              f"{be['NO_LADDER_net'].mean():+.1f} bp → Plan C {be['PLAN_C_net'].mean():+.1f} bp")
        print(f"    其中真被救回 (无阶梯将亏损) {len(rescued)} 笔 ({len(rescued)/len(be):.0%}), "
              f"被救金额 {rescued['NO_LADDER_net'].sum():+.0f} → {rescued['PLAN_C_net'].sum():+.0f} bp")
        lost_upside = be[be["TRAIL_ONLY_net"] > be["PLAN_C_net"]]
        print(f"    追踪腿若在场能吃到的更大离场 (TRAIL_ONLY 更优) {len(lost_upside)} 笔, "
              f"放弃 {lost_upside['TRAIL_ONLY_net'].sum() - lost_upside['PLAN_C_net'].sum():+.0f} bp")
    tr = tdf[tdf["cls"] == "trailing_lock"]
    if len(tr):
        print(f"  真追踪出场 {len(tr)} 笔: Plan C {tr['PLAN_C_net'].mean():+.1f} bp | "
              f"仅保本不追踪 {tr['BE_ONLY_net'].mean():+.1f} bp | 无阶梯 {tr['NO_LADDER_net'].mean():+.1f} bp")
    to = tdf[tdf["cls"] == "timeout"]
    if len(to):
        print(f"  超时出场 {len(to)} 笔 ({len(to)/len(tdf):.0%}): 净均 {to['PLAN_C_net'].mean():+.1f} bp | "
              f"MFE 中位 {to['mfe'].median():+.0f} bp (持有期内曾有的最大浮盈)")

    # ── 五、轮换池内子集 (与官方 +16.53% 池层口径调和) ──
    print("\n" + "=" * 100)
    print("【五】轮换池内子集消融 (官方 universe_rolling_v2.json 池 × 14D 窗口内的交易)")
    print("=" * 100)
    official = json.loads((_QUANT_DIR / "data" / "universe_rolling_v2.json").read_text(encoding="utf-8"))
    spans = []
    for ed_str, pool in official.items():
        ed = pd.Timestamp(ed_str)
        for e in pool:
            spans.append((e["symbol"].replace("USDT", ""), ed, ed + pd.Timedelta(days=14)))
    def in_pool(r):
        base = r["symbol"].replace("USDT", "")
        ed = pd.Timestamp(r["entry_date"])
        return any(b == base and s <= ed < e for b, s, e in spans)
    mask = tdf.apply(in_pool, axis=1)
    sub = tdf[mask]
    print(f"  池内交易 {len(sub)}/{len(tdf)} 笔 (标的×窗口命中)")
    if len(sub):
        pool_lines = [f"- 池内交易 {len(sub)}/{len(tdf)} 笔; "
                      f"全阶梯差 (PLAN_C − NO_LADDER) = "
                      f"**{sub['PLAN_C_net'].mean() - sub['NO_LADDER_net'].mean():+.1f} bp/笔** "
                      f"(总和差 {sub['PLAN_C_net'].sum() - sub['NO_LADDER_net'].sum():+.0f} bp)"]
        print(f"  {'变体':<12} {'净bp/笔':>9} {'胜率':>7} {'总和bp':>10}")
        for v in VARIANTS:
            s = sub[f"{v}_net"]
            print(f"  {v:<12} {s.mean():>+9.1f} {(s>0).mean():>7.1%} {s.sum():>+10.0f}")
        print(f"\n  池内全阶梯差 (PLAN_C − NO_LADDER): "
              f"{sub['PLAN_C_net'].mean() - sub['NO_LADDER_net'].mean():+.1f} bp/笔 | "
              f"总和差 {sub['PLAN_C_net'].sum() - sub['NO_LADDER_net'].sum():+.0f} bp")
        for rg in REGIMES_ORDER:
            g = sub[sub["regime"] == rg]
            if len(g):
                line = (f"    {rg:<8} {len(g):>4} 笔 | PLAN_C {g['PLAN_C_net'].mean():>+7.1f} | "
                        f"NO_LADDER {g['NO_LADDER_net'].mean():>+7.1f} | "
                        f"差 {g['PLAN_C_net'].mean() - g['NO_LADDER_net'].mean():>+6.1f}")
                print(line)
                pool_lines.append(line.strip())
    else:
        pool_lines = ["- 池内无交易样本"]
    return tdf, agg_rows, var_stats, reg_lines, pool_lines


def main():
    print("🔬 exit_path_study — 出场侧路径研究 + Plan C 阶梯消融")
    print(f"  预设: fixed_sl={DUAL_MODE_V20['fixed_sl']} trailing={DUAL_MODE_V20['trailing_sl']} "
          f"be={DUAL_MODE_V20['be_threshold']}+{DUAL_MODE_V20['be_buffer']} "
          f"tp={DUAL_MODE_V20['take_profit']} max_hold=3")
    results = {}
    for db_key in ("alpha_os", "hl"):
        results[db_key] = run_db(db_key)

    # ── 报告 ──
    lines = [
        "# XNLH 出场侧 MFE/MAE 路径研究 + Plan C 阶梯消融报告 (ZCode 线方向二)", "",
        "- **脚本**: `quant/research/exit_path_study.py`",
        "- **命令**: `python quant/research/exit_path_study.py`",
        "- **数据**: alpha_os.db (截止 2026-09-10 11:00 UTC) + hyperliquid_1h.db (截止 2026-09-06 15:00 UTC), 均 mode=ro",
        "- **信号**: build_dual_mode_opening_signal 物理同源 + DUAL_MODE_V20_SIGNAL | **引擎**: SLTPEngine(**DUAL_MODE_V20)",
        "- **方法**: 引擎交易=入场锚点+真值; PLAN_C 复刻对账; 同入场只换抬止损规则跑三反事实",
        "  (NO_LADDER 只留初始SL / BE_ONLY 只保本 / TRAIL_ONLY 旧版纯追踪)",
        "- **成本**: 四变体统一公式 (双边 taker + 出场滑点腿按类型 + 资金费估计)",
        "- **研究边界**: what-if 证据, 不构成出场规则变更指令 (铁律适用); n 与口径详见正文", "",
    ]
    for db_key, res in results.items():
        if res is None:
            continue
        tdf, agg_rows, var_stats, reg_lines, pool_lines = res
        lines += [f"## 数据集: {db_key}", "",
                  f"- 交易样本: **{len(tdf)} 笔** (含 MFE/MAE 逐笔路径)", "",
                  "### 出场类型画像 (引擎真值)", "",
                  "| 类型 | 笔数 | 胜率 | 净bp/笔 | MFE均值 | MAE均值 |",
                  "|:---|---:|---:|---:|---:|---:|"]
        for cls, a in agg_rows.items():
            lines.append(f"| {cls} | {a['n']} | {a['wr']:.1%} | {a['net']:+.1f} | {a['mfe']:.0f} | {a['mae']:.0f} |")
        lines += ["", "### 阶梯消融 (同入场)", "",
                  "| 变体 | 净bp/笔 | 胜率 | 总和bp | 日曲线MDD |",
                  "|:---|---:|---:|---:|---:|"]
        for v in VARIANTS:
            s = var_stats[v]
            lines.append(f"| {v} | {s['mean']:+.1f} | {s['wr']:.1%} | {s['sum']:+.0f} | {s['mdd']:.1%} |")
        lines += ["",
                  f"- 全阶梯贡献 (PLAN_C − NO_LADDER): **{var_stats['PLAN_C']['mean'] - var_stats['NO_LADDER']['mean']:+.1f} bp/笔**",
                  f"- 保本锁贡献 (BE_ONLY − NO_LADDER): **{var_stats['BE_ONLY']['mean'] - var_stats['NO_LADDER']['mean']:+.1f} bp/笔**",
                  f"- 追踪腿贡献 (PLAN_C − BE_ONLY): **{var_stats['PLAN_C']['mean'] - var_stats['BE_ONLY']['mean']:+.1f} bp/笔**",
                  f"- vs 旧版纯追踪 (PLAN_C − TRAIL_ONLY): **{var_stats['PLAN_C']['mean'] - var_stats['TRAIL_ONLY']['mean']:+.1f} bp/笔**",
                  "", "### 分 regime (净bp/笔)", "",
                  "| 状态 | 笔数 | " + " | ".join(VARIANTS) + " | 全阶梯差 |",
                  "|:---|---:|" + "---:|" * 5]
        for rg, n, means, diff in reg_lines:
            lines.append(f"| {rg} | {n} | " + " | ".join(f"{means[v]:+.1f}" for v in VARIANTS) + f" | {diff:+.1f} |")
        lines += ["", "### 轮换池内子集 (与官方池层口径调和)", ""] + [f"{l}" for l in pool_lines]
        lines.append("")
    lines += ["## 边界与注意", "",
              "- 分类口径: mfe≥2.45% → trailing_lock | 1.45%≤mfe<2.45% → be_lock | 其余 → initial_sl (引擎将保本锁命中归为 trailing_sl)。",
              "- 反事实变体继承引擎的入场/动态初始SL/信号翻转/超时, 仅替换抬止损规则; PLAN_C 复刻与引擎对账的出场类型一致率见控制台输出。",
              "- 成本为统一近似口径 (资金费按 bars_held 线性估计), 变体间可比; 绝对值与引擎权益口径有差异。",
              "- regime 标签事后计算 (归因合法); 样本量以各表笔数为准, 结论以方向性证据为度。",
              "- 本报告为研究证据, 不构成对 Plan C 参数的任何修改建议。", ""]
    out = _HERE / "EXIT_PATH_STUDY_20260912.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n📄 报告已导出: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
