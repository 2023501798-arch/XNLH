#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
vol_tilt_study.py — 波动率族因子选股倾斜独立实证 (ZCode 线, standby/ 之外)
==========================================================================
背景: 09-11 全扫描 (94 因子) + 中间价真伪检验 (auth_scan) 的唯一幸存家族 =
     波动率族 (atr_pct / hl_range / vol / shadow, close->mid IC 保留 103%~143%)。
     短反转族 (rev_6 / rsi_14 / boll_z) 全数证伪为 close 偏差伪信号。
     本脚本把波动率族从"通过检验"推进到"独立选股倾斜"的完整实证, 三问:

  Q1  剔除 close 偏差与 in-sample 符号后还剩多少收益?
      → 诚实入场 (信号 bar 次根 open 市价) + 训练段定符号 + OOS 分段
  Q2  分状态稳不稳? 会不会像 exp_30d 在急坠周反号 (-0.589 先例)?
      → regime x gate IC 矩阵
  Q3  与现役 dual_mode_1h 组合有没有增量?
      → 逐日相关 + 现役亏损日补位 + 等权叠加 4 段稳健性

口径 (全部只读消费, 不写任何现有文件):
  - 行情: quant/data/hyperliquid_1h.db, 61 只 XYZ- 股票型 (>=2000 bars)
  - 面包度: quant/data/alpha_os.db 生产同源 (坑: 不能用 HL 库算, 见 standby/README)
  - 前向: h=3 bars, 入场 = 信号 bar 次根 open, 出场 = 持有 3 bar 后 close
  - 费率双口径: A=Tier0 乐观 (taker 0.9bp + maker 0.3bp) / B=broker.py 保守 (4.5bp + 1.5bp)
    (仓库内费率存在 10x 分歧, 见 standby/README 坑 3)
  - 因子: factor_miner.FACTOR_REGISTRY (与 09-11 扫描/真伪检验同一实现)

数据截止: hyperliquid_1h.db = 2026-09-06 15:00 UTC (与 09-11 底稿同源同截止)
用法: python quant/research/vol_tilt_study.py
"""
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent            # quant/research/lindongbao
_RESEARCH = _HERE.parents[1]                           # quant/research (公共层)
_QUANT_DIR = _HERE.parents[2]                      # quant
_ROOT = _HERE.parents[3]                           # 工作区根
for p in (str(_ROOT), str(_QUANT_DIR), str(_RESEARCH), str(_HERE)):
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

from factor_lab import load_universe_data
from factor_miner import FACTOR_REGISTRY
from regime_profiler import load_symbols, load_breadth_state
from regime_factor_lab import build_regime_frame
from trading.signal_builder import build_breakout_opening_signal

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DB = _QUANT_DIR / "data" / "hyperliquid_1h.db"
BREADTH_DB = _QUANT_DIR / "data" / "alpha_os.db"
HOLD = 3
MIN_BARS = 2000
FEE_A = (0.9, 0.3)      # Tier0 乐观: taker 入 + maker 出 (bp)
FEE_B = (4.5, 1.5)      # broker.py 保守 (bp)
PERIODS_PER_YEAR = 8 * 252

FACTORS = ["atr_pct_48", "atr_pct_24", "atr_pct_12", "atr_pct_6",
           "hl_range_48", "hl_range_24", "hl_range_12",
           "vol_48", "vol_24", "vol_12",
           "upper_shadow_48", "upper_shadow_24", "upper_shadow_12",
           "lower_shadow_48", "rel_strength_24", "vp_trend_48", "vol_trend_12"]


# ---------------------------------------------------------------- panel
def build_panel(name, data):
    func, param = FACTOR_REGISTRY[name]
    rows = []
    for sym, df in data.items():
        try:
            f = func(df, param) if param is not None else func(df)
        except Exception:
            continue
        if f is None or f.isna().all():
            continue
        fwd = df["close"].shift(-HOLD) / df["close"] - 1.0
        rows.append(pd.DataFrame({
            "ts": pd.to_datetime(df["ts"]), "symbol": sym,
            "factor": f.values, "fwd": fwd.values}))
    if not rows:
        return pd.DataFrame()
    p = pd.concat(rows, ignore_index=True).dropna(subset=["factor"])
    p = p[p["ts"].dt.dayofweek < 5]
    return p


def ic_by_ts(panel):
    """逐 ts 截面 Spearman (秩 Pearson 等价, 向量化)"""
    F = panel.pivot(index="ts", columns="symbol", values="factor")
    R = panel.pivot(index="ts", columns="symbol", values="fwd")
    mask = F.notna() & R.notna()
    a = F.rank(axis=1).where(mask)
    b = R.rank(axis=1).where(mask)
    am, bm = a.mean(axis=1), b.mean(axis=1)
    va = a.pow(2).mean(axis=1) - am.pow(2)
    vb = b.pow(2).mean(axis=1) - bm.pow(2)
    cov = a.mul(b, axis=0).mean(axis=1) - am * bm
    ic = cov / np.sqrt(va * vb.clip(lower=1e-18))
    return ic[mask.sum(axis=1) >= 5].dropna()


def ic_stats(ic):
    if ic is None or len(ic) == 0:
        return {"ic": np.nan, "icir": np.nan, "t": np.nan, "n": 0}
    m, s = float(ic.mean()), float(ic.std())
    return {"ic": m, "icir": m / (s + 1e-12),
            "t": m / (ic.std(ddof=1) / np.sqrt(len(ic)) + 1e-12), "n": len(ic)}


# ------------------------------------------------------- portfolio sim
def portfolio_daily(panel, data, sign, mode, max_symbols=5):
    p = panel.copy()
    p["rk"] = p.groupby("ts")["factor"].rank(pct=True)
    idx_map = {}
    for sym, df in data.items():
        idx_map[sym] = {t: i for i, t in enumerate(pd.to_datetime(df["ts"]))}
    if mode == "LS":
        longs = (p[p["rk"] >= 0.8].sort_values("factor", ascending=False)
                 .groupby("ts").head(max_symbols))
        shorts = (p[p["rk"] <= 0.2].sort_values("factor")
                  .groupby("ts").head(max_symbols))
        longs, shorts = longs.copy(), shorts.copy()
        longs["dir"], shorts["dir"] = sign, -sign
        sig = pd.concat([longs, shorts])
    else:
        sig = (p[p["rk"] >= 0.8].sort_values("factor", ascending=False)
               .groupby("ts").head(max_symbols)).copy()
        sig["dir"] = sign
    # 换手率 (每期双侧权重变动)
    turnover = _turnover(sig, mode)
    rows = []
    for row in sig.itertuples():
        i = idx_map.get(row.symbol, {}).get(row.ts)
        if i is None:
            continue
        df = data[row.symbol]
        if i + 1 >= len(df):
            continue
        entry = float(df["open"].iloc[i + 1])
        if not np.isfinite(entry) or entry <= 0:
            continue
        ex = min(i + 1 + HOLD, len(df) - 1)
        exit_p = float(df["close"].iloc[ex])
        r = (exit_p / entry - 1.0) * row.dir
        rows.append({"date": row.ts.date(), "symbol": row.symbol, "ret": r})
    return pd.DataFrame(rows), turnover


def _turnover(sig, mode):
    """每期组合双边换手率均值 (1.0=全额换仓)"""
    tot = []
    for _, g in sig.groupby("ts"):
        d = {}
        for r in g.itertuples():
            d[r.symbol] = d.get(r.symbol, 0.0) + (1.0 if r.dir > 0 else -1.0)
        tot.append(d)
    if len(tot) < 2:
        return np.nan
    costs = []
    for prev, cur in zip(tot, tot[1:]):
        keys = set(prev) | set(cur)
        costs.append(sum(abs(cur.get(k, 0.0) - prev.get(k, 0.0))
                         for k in keys) / (2.0 * max(len(cur), 1)))
    return float(np.mean(costs))


def metrics(daily, periods_per_year=PERIODS_PER_YEAR):
    if daily is None or len(daily) == 0:
        return None
    m, s = float(daily.mean()), float(daily.std())
    eq = pd.Series(np.insert((1 + daily).cumprod().to_numpy(), 0, 1.0))   # [R07]
    return {"days": len(daily), "mean_bp": m * 1e4, "std_bp": s * 1e4,
            "sharpe": m / (s + 1e-12) * np.sqrt(periods_per_year),
            "mdd": float((eq / eq.cummax() - 1).min()),
            "win": float((daily > 0).mean()), "cum": float(eq.iloc[-1] - 1)}


def fmt(r):
    if not r:
        return f"{'(空)':>58}"
    return (f"{r['days']:>5} {r['mean_bp']:>+9.2f} {r['std_bp']:>8.1f} "
            f"{r['sharpe']:>10.2f} {r['mdd']:>8.1%} {r['win']:>6.1%} {r['cum']:>+8.1%}")


HEADER = (f"  {'方案':<26} {'天数':>5} {'日均bp':>9} {'波动bp':>9} "
          f"{'年化Sharpe':>11} {'MDD':>9} {'胜率':>7} {'累计':>9}")


# ---------------------------------------------------------------- incumbent
def incumbent_trades(data, hold=HOLD):
    """现役 dual_mode_1h: 逐日每标的首次信号 (与 standby_eval 同口径, 本地复刻)"""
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
        d = d[d["ts"].dt.dayofweek < 5].reset_index(drop=True)
        if d.empty:
            continue
        d["date"] = d["ts"].dt.date
        seen = set()
        for k in list(d.index[d["signal"] != 0]):
            dt = d.loc[k, "date"]
            if dt in seen:
                continue
            seen.add(dt)
            sig = int(d.loc[k, "signal"])
            tgt = min(k + hold, len(d) - 1)
            rows.append({"date": dt, "symbol": sym,
                         "ret": (float(d.loc[tgt, "close"]) / float(d.loc[k, "close"]) - 1.0) * sig})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- main
def main():
    print("🔬 vol_tilt_study — 波动率族选股倾斜独立实证")
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, MIN_BARS)
    finally:
        conn.close()
    data = load_universe_data(DB, syms)
    n_bars = max(len(df) for df in data.values())
    last_ts = max(pd.to_datetime(df["ts"]).max() for df in data.values())
    print(f"  标的 {len(data)} 只 | 数据截止 {last_ts} (UTC) | 库: {DB.name} (mode=ro)")

    regime_df = build_regime_frame(DB, MIN_BARS)
    gate_df, _ = load_breadth_state(str(BREADTH_DB), list(regime_df.index))
    gate = gate_df.set_index(pd.to_datetime(gate_df["date"]).dt.date)["gate"]
    regime_by_date = {d.date(): r for d, r in regime_df["regime"].items()}

    # ---- Q1: 全因子 训练/OOS IC + 符号纪律 ----
    print("\n" + "=" * 100)
    print("【Q1】波动率族 逐 ts 截面 IC — 训练段 (前70%) 定符号, OOS (后30%) 验证")
    print("=" * 100)
    panels, ic_all = {}, {}
    for name in FACTORS:
        p = build_panel(name, data)
        if p.empty:
            continue
        panels[name] = p
        ic = ic_by_ts(p)
        cut = ic.index[int(len(ic) * 0.7)]
        ic_all[name] = {"train": ic_stats(ic[ic.index < cut]),
                        "oos": ic_stats(ic[ic.index >= cut])}
        s_tr = ic_all[name]["train"]
        s_oo = ic_all[name]["oos"]
        keep = "✅" if (s_tr["ic"] > 0 and s_oo["ic"] > 0) else "⚠️"
        print(f"  {name:<18} train IC {s_tr['ic']:+.4f} (t {s_tr['t']:+6.1f}, n {s_tr['n']:>4}) | "
              f"OOS IC {s_oo['ic']:+.4f} (t {s_oo['t']:+6.1f}, n {s_oo['n']:>4}) | 双段同号 {keep}")

    # ---- 组合模拟 (旗舰 + 训练段 IC 最强 3 个) ----
    ranked = sorted(FACTORS, key=lambda n: ic_all.get(n, {}).get("train", {}).get("ic", -9),
                    reverse=True)
    deep = [n for n in dict.fromkeys(["atr_pct_48", "rel_strength_24"] + ranked[:2])
            if n in panels]
    print(f"\n  深评组合: {', '.join(deep)} (旗舰 atr_pct_48 + 训练段 IC 前三)")

    inc = incumbent_trades(data)
    inc_daily_all = inc.groupby("date")["ret"].mean()
    results = {}
    for name in deep:
        p = panels[name]
        ic = ic_by_ts(p)
        cut = ic.index[int(len(ic) * 0.7)]
        sign = 1.0 if ic[ic.index < cut].mean() > 0 else -1.0
        oos_ts = set(ic[ic.index >= cut].index)
        for mode in ("LS", "TILT"):
            trades, to = portfolio_daily(p, data, sign, mode)
            if trades.empty:
                continue
            daily_all = trades.groupby("date")["ret"].mean()
            daily_all.index = pd.to_datetime(daily_all.index)
            daily_oos = daily_all[daily_all.index.isin(oos_ts)]
            results[(name, mode)] = {"daily": daily_all, "oos": daily_oos, "turnover": to,
                                     "sign": sign}
        # 表格
        print(f"\n  ── {name} (训练段符号 = {'高波动做多' if sign > 0 else '低波动做多'}) ──")
        print("  " + "-" * 96)
        print(f"  {'口径':<26} {'天数':>5} {'日均bp':>9} {'波动bp':>9} {'年化Sharpe':>11} {'MDD':>9} {'胜率':>7} {'累计':>9}")
        for mode in ("LS", "TILT"):
            r = results.get((name, mode))
            if not r:
                continue
            for fee_label, fee in (("A=Tier0(0.9+0.3bp)", FEE_A), ("B=保守(4.5+1.5bp)", FEE_B)):
                fee_tot = sum(fee) / 1e4
                d = r["daily"] - fee_tot
                o = r["oos"] - fee_tot
                print(f"  {mode} 全样本 @{fee_label:<16} {fmt(metrics(d))}")
                print(f"  {mode} OOS段   @{fee_label:<16} {fmt(metrics(o))}")
            print(f"    期均换手 {r['turnover']:.2f}")

    # ---- Q2: regime x gate IC 矩阵 (急坠反号检查) ----
    print("\n" + "=" * 100)
    print("【Q2】分状态 IC 矩阵 — 全样本逐 ts IC 按当日 regime x gate 分组 (急坠反号检查)")
    print("=" * 100)
    for name in ["atr_pct_48", "rel_strength_24"]:
        if name not in panels:
            continue
        ic = ic_by_ts(panels[name])
        df = pd.DataFrame({"ts": ic.index})
        df["date"] = df["ts"].dt.date
        df["regime"] = df["date"].map(regime_by_date)
        df["gate"] = df["date"].map(gate)
        df["ic"] = ic.values
        print(f"\n  ── {name} ──")
        print(f"  {'状态':<8} {'门禁':<5} {'IC':>8} {'ICIR':>7} {'t':>7} {'期数':>6}")
        for (rg, gt), g in df.dropna(subset=["regime"]).groupby(["regime", "gate"]):
            s = ic_stats(g["ic"])
            if s["n"] < 30:
                continue
            flag = "  ← 急坠反号检查" if rg == "单边急跌" else ""
            print(f"  {rg:<8} {gt:<5} {s['ic']:>+8.4f} {s['icir']:>+7.2f} {s['t']:>+7.1f} {s['n']:>6}{flag}")

    # ---- Q3: 与现役互补性 + 叠加 ----
    print("\n" + "=" * 100)
    print("【Q3】与现役 dual_mode_1h 的互补性 (费率 A 口径, 组合日均差分前先各扣费)")
    print("=" * 100)
    for name in deep:
        r = results.get((name, "LS"))
        if not r:
            continue
        tilt = results.get((name, "TILT"))
        d_ls = r["daily"] - sum(FEE_A) / 1e4
        d_tl = tilt["daily"] - sum(FEE_A) / 1e4 if tilt else None
        inc_d = inc_daily_all.copy()
        inc_d.index = pd.to_datetime(inc_d.index)
        for label, dd in (("LS", d_ls), ("TILT", d_tl)):
            if dd is None:
                continue
            idx = inc_d.index.intersection(dd.index)
            corr = float(inc_d.loc[idx].corr(dd.loc[idx])) if len(idx) > 2 else np.nan
            loss_days = inc_d.loc[idx][inc_d.loc[idx] < 0]
            bak_in_loss = dd.reindex(loss_days.index)
            print(f"\n  ── {name} {label} vs 现役 ──")
            print(f"  逐日相关 {corr:+.4f} (重叠 {len(idx)} 天) | "
                  f"现役亏损日 {len(loss_days)} 天: 现役 {loss_days.mean()*1e4:+.1f} bp, "
                  f"倾斜同期 {bak_in_loss.mean()*1e4:+.1f} bp, 为正占比 {(bak_in_loss>0).mean():.1%}")
        # 叠加 4 段 (全工作日, LS 口径)
        days = sorted(set(inc_d.index) | set(d_ls.index))
        ser_inc = pd.Series([inc_d.get(d, 0.0) for d in days])
        ser_bak = pd.Series([d_ls.get(d, 0.0) for d in days])
        ov = (ser_inc + ser_bak) / 2.0
        print(f"  4 段稳健性 (日均bp/Sharpe):")
        n = len(days)
        seg = n // 4
        sh_i, sh_o = [], []
        for i in range(4):
            sl = slice(i * seg, n if i == 3 else (i + 1) * seg)
            rng = (f"{pd.Timestamp(days[sl.start]).date()}~{pd.Timestamp(days[sl.stop-1]).date()}")
            mi = metrics(ser_inc.iloc[sl])
            mo = metrics(ov.iloc[sl])
            sh_i.append(mi["sharpe"])
            sh_o.append(mo["sharpe"])
            print(f"    段{i+1} {rng}  现役 {mi['mean_bp']:+6.1f}/{mi['sharpe']:5.2f}  "
                  f"叠加 {mo['mean_bp']:+6.1f}/{mo['sharpe']:5.2f}")
        print(f"    叠加 vs 现役 Sharpe 更优段数: {sum(o>i for o,i in zip(sh_o, sh_i))}/4")

    print("\n⚠️ 口径注意:")
    print("  1. 生产 AssetScore v2 的 ATR 链式重排已在质量同档内采集了部分高波动偏好,")
    print("     本研究的倾斜增量在真实生产中会小于其对裸现役的增量 (方向性结论仍有效)。")
    print("  2. regime 标签为当日全天数据事后计算 (条件分析合法), 实盘接入需无前视判定器。")
    print("  3. 单边急跌分组期数少, 反号检查结论属方向性证据而非定论。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
