#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 费率敏感性扫描 (fee_sensitivity)
==========================================
**方向 B**: HL 迁移把费率从 CEX 水平降到 1/10 —— 所有"因成本被否"的结论都要重验。

核心事实 (由 `live_baseline_eval.py` 实测):
    生产默认费率 (taker 5bp / maker 2bp) → 累计 +9.06%
    HL 极限费率 (0.45bp / 0.15bp)        → 累计 +29.66%
    ────────────────────────────────────────────────
    空间 +20.60 pp

**本脚本问**: 哪些候选因子的**毛收益为正、但被高费率吃光**?
→ 在 HL 低费率环境下会复活。

判据 (复活候选):
    毛收益 > 0  且  净@生产费率 ≤ 0  且  净@HL费率 > 0

方法: 费用是**固定每笔扣减** (`r = 净价差 − fee`), 故先算毛收益序列,
      再对所有费率档一次性重算 —— 无需重复回测。

用法:
  python quant/research/lindongbao/tools/fee_sensitivity.py
  python quant/research/lindongbao/tools/fee_sensitivity.py --db quant/data/alpha_os.db
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
_RESEARCH = _HERE.parents[1]
_QUANT_DIR = _RESEARCH.parent
for _p in [str(_QUANT_DIR), str(_RESEARCH), str(_HERE)]:
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)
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

from factor_lab import find_available_db, load_universe_data   # noqa: E402
from regime_profiler import load_symbols                        # noqa: E402
from regime_factor_lab import BUILTIN, CUSTOM                   # noqa: E402
from standby_eval import backup_trades                          # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# (标签, taker_bp, exit_bp) —— 市价入 + 挂单出
FEE_LEVELS = [
    ("HL极限", 0.15, 0.05),
    ("沙盒现用", 0.9, 0.3),
    ("HL_Tier0", 4.5, 1.5),
    ("生产默认", 5.0, 2.0),
    ("高摩擦", 8.0, 3.0),
]
HL_LOW = "HL极限"
PROD = "生产默认"


def daily_stats(ser_bp):
    """日频 bp 序列 → Sharpe / MDD / 累计"""
    r = ser_bp / 1e4
    eq = pd.Series(np.insert((1 + r).cumprod().to_numpy(), 0, 1.0))   # [R07]
    m, s = float(r.mean()), float(r.std())
    return {
        "sharpe": m / (s + 1e-12) * np.sqrt(252),
        "mdd": float((eq / eq.cummax() - 1).min()),
        "cum": float(eq.iloc[-1] - 1),
        "win": float((ser_bp > 0).mean()),
    }


def main():
    ap = argparse.ArgumentParser(description="费率敏感性扫描")
    ap.add_argument("--db", default=str(_QUANT_DIR / "data" / "hyperliquid_1h.db"))
    ap.add_argument("--hold", type=int, default=3)
    ap.add_argument("--min-bars", type=int, default=2000)
    ap.add_argument("--max-symbols", type=int, default=5)
    args = ap.parse_args()

    db_path = find_available_db(args.db)
    print("=" * 112)
    print("凛冬堡 · 费率敏感性扫描 — 哪些因子在 HL 低费率下复活?")
    print("=" * 112)
    print(f"  数据源: {Path(db_path).name}")

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        syms = load_symbols(conn, args.min_bars)
    finally:
        conn.close()
    data = load_universe_data(db_path, syms)
    print(f"  标的 {len(data)} 只 | 持有 {args.hold} bar | 每期最多 {args.max_symbols} 只")

    factors = list(BUILTIN) + list(CUSTOM)
    rows = []
    for name in factors:
        try:
            bt = backup_trades(name, data, args.hold,
                               taker_bp=0.0, exit_bp=0.0,
                               max_symbols=args.max_symbols)
        except Exception as e:
            print(f"  ⚠ {name}: {type(e).__name__}: {e}")
            continue
        if bt.empty or len(bt) < 20:
            continue
        bt["date"] = pd.to_datetime(bt["date"])
        gross = bt.groupby("date")["ret"].mean() * 1e4          # bp/天 毛
        n_days = len(gross)
        n_syms = len(data)
        trades_per_day = len(bt) / max(n_days, 1)
        turnover = trades_per_day / max(n_syms, 1)
        hl_s = daily_stats(gross - 0.20)      # HL 极限费率 (0.15+0.05)
        pr_s = daily_stats(gross - 7.0)       # 生产默认 (5+2)
        rec = {"factor": name, "gross": gross.mean(), "turnover": turnover,
               "n_days": n_days, "trades": len(bt),
               "tr_mean": float(bt["ret"].mean()) * 1e4,
               "tr_sharpe": float(bt["ret"].mean() / (bt["ret"].std() + 1e-12)),
               "tr_win": float((bt["ret"] > 0).mean()),
               "tr_per_day": len(bt) / max(n_days, 1),
               "hl_sharpe": hl_s["sharpe"], "hl_mdd": hl_s["mdd"],
               "hl_cum": hl_s["cum"], "hl_win": hl_s["win"],
               "prod_cum": pr_s["cum"]}
        for tag, t, e in FEE_LEVELS:
            rec[tag] = gross.mean() - (t + e)
        rows.append(rec)

    if not rows:
        print("  ❌ 无有效因子")
        return 1

    df = pd.DataFrame(rows).sort_values("gross", ascending=False)
    print("\n" + "=" * 126)
    print("【1】费率敏感性全表 (单位 bp/天, 按毛收益排序)")
    print("=" * 126)
    hdr = (f"  {'因子':<22} {'毛每笔':>7} {'HL净每笔':>9} {'笔数':>7} {'笔/天':>6} "
           f"{'每笔Sharpe':>10} {'笔胜率':>7} {'HL_Sharpe':>9} {'HL_MDD':>7} {'HL累计':>8}  结论")
    print(hdr)
    print("  " + "-" * 128)
    revived = []
    for r in df.itertuples():
        net_prod = getattr(r, PROD)
        net_hl = getattr(r, HL_LOW)
        if net_prod <= 0 < net_hl and r.gross > 0:
            verdict = "⭐ 低费率复活"
            revived.append(r)
        elif net_prod <= 0 and net_hl <= 0:
            verdict = "❌ 各费率皆亏"
        elif net_prod > 0 and net_hl > 0:
            verdict = "✅ 全费率可行"
        else:
            verdict = "⚠ 异常"
        print(f"  {r.factor:<22} {r.tr_mean:>+7.2f} {r.tr_mean - 0.2:>+9.2f} "
              f"{r.trades:>7} {r.tr_per_day:>6.1f} {r.tr_sharpe:>10.3f} "
              f"{r.tr_win:>6.1%} {r.hl_sharpe:>9.2f} {r.hl_mdd:>6.1%} "
              f"{r.hl_cum:>+8.1%}  {verdict}")

    # ── 现役对照 (同口径: 每笔指标) ──
    from standby_eval import incumb_trades
    it = incumb_trades(data, args.hold)
    it["date"] = pd.to_datetime(it["date"])
    inc_gross = it.groupby("date")["ret"].mean() * 1e4
    inc_hl = daily_stats(inc_gross - 0.20)
    print("\n  ── 现役对照 (dual_mode_1h, 同口径) ──")
    print(f"  {'现役 dual_mode_1h':<22} {it['ret'].mean()*1e4:>+7.2f} "
          f"{it['ret'].mean()*1e4 - 0.2:>+9.2f} {len(it):>7} "
          f"{len(it)/len(inc_gross):>6.1f} "
          f"{it['ret'].mean()/(it['ret'].std()+1e-12):>10.3f} "
          f"{(it['ret']>0).mean():>6.1%} {inc_hl['sharpe']:>9.2f} "
          f"{inc_hl['mdd']:>6.1%} {inc_hl['cum']:>+8.1%}  ← 基准")
    print(f"\n  注: 因子笔数远超现役 ({df['tr_per_day'].median():.0f}/天 vs "
          f"{len(it)/len(inc_gross):.0f}/天) → 日频 Sharpe 含**分散效应**, "
          f"**每笔Sharpe** 才是同频可比指标")

    print("\n" + "=" * 112)
    print("【2】结论")
    print("=" * 112)
    if revived:
        print(f"  ⭐ **{len(revived)} 个因子在 HL 低费率下复活** (毛>0 且 生产费率下亏 且 HL 下赚):\n")
        print(f"  {'因子':<22} {'毛bp':>8} {'生产费率':>10} {'HL费率':>10} {'提升':>10}")
        print("  " + "-" * 62)
        for r in sorted(revived, key=lambda x: -(getattr(x, HL_LOW) - getattr(x, PROD))):
            d = getattr(r, HL_LOW) - getattr(r, PROD)
            print(f"  {r.factor:<22} {r.gross:>+8.2f} {getattr(r, PROD):>+10.2f} "
                  f"{getattr(r, HL_LOW):>+10.2f} {d:>+10.2f}")
        print("\n  ⇒ 这些是**只因成本而被否**的候选, 值得在 HL 环境下重走完整评估")
    else:
        print("  ❌ 无因子符合'低费率复活'条件")
    n_all_ok = int(((df[PROD] > 0) & (df[HL_LOW] > 0)).sum())
    n_none = int(((df[PROD] <= 0) & (df[HL_LOW] <= 0)).sum())
    print(f"\n  概览: 全费率可行 {n_all_ok} 个 | 各费率皆亏 {n_none} 个 | "
          f"共测 {len(df)} 个因子")

    # ── 【3】与现役的相关性 + 等权组合 (Gate 3 检查) ──
    print("\n" + "=" * 112)
    print("【3】候选 × 现役: 相关性 (Gate 3 门槛 <0.30) 与等权组合效果")
    print("=" * 112)
    print(f"  {'候选因子':<22} {'相关r':>8} {'现役Sharpe':>11} {'因子Sharpe':>11} "
          f"{'组合Sharpe':>11} {'组合累计':>10} {'组合MDD':>9}  判定")
    print("  " + "-" * 100)
    inc_base = daily_stats(inc_gross - 0.20)
    combos = []
    for r in sorted(revived, key=lambda x: -x.tr_mean)[:6]:
        name = r.factor
        try:
            bt = backup_trades(name, data, args.hold, taker_bp=0.0, exit_bp=0.0,
                               max_symbols=args.max_symbols)
        except Exception:
            continue
        if bt.empty:
            continue
        bt["date"] = pd.to_datetime(bt["date"])
        fac_g = bt.groupby("date")["ret"].mean() * 1e4
        common = inc_gross.index.intersection(fac_g.index)
        if len(common) < 30:
            continue
        a, b_ = inc_gross[common] - 0.20, fac_g[common] - 0.20
        corr = float(np.corrcoef(a.values, b_.values)[0, 1])
        fs = daily_stats(b_)
        comb = (a + b_) / 2.0
        cs = daily_stats(comb)
        ok = "✅ 可组合" if corr < 0.30 and cs["sharpe"] > inc_base["sharpe"] else "⚠"
        combos.append((name, corr, fs, cs))
        print(f"  {name:<22} {corr:>+8.3f} {inc_base['sharpe']:>11.2f} "
              f"{fs['sharpe']:>11.2f} {cs['sharpe']:>11.2f} {cs['cum']:>+10.1%} "
              f"{cs['mdd']:>8.1%}  {ok}")

    print("\n" + "=" * 112)
    print("【4】最终判读")
    print("=" * 112)
    best = max(combos, key=lambda x: x[3]["sharpe"]) if combos else None
    if best:
        print(f"  最佳组合: 现役 + {best[0]} 等权")
        print(f"    相关性 {best[1]:+.3f} | 组合 Sharpe {best[3]['sharpe']:.2f} "
              f"(单现役 {inc_base['sharpe']:.2f}, 提升 "
              f"{(best[3]['sharpe'] / inc_base['sharpe'] - 1) * 100:+.0f}%)")
        print(f"    组合累计 {best[3]['cum']:+.1%} | MDD {best[3]['mdd']:.1%}")
    print("\n  ⚠ 口径提醒: 本节为日频'每笔平均收益'近似, 未含并发上限/保证金/滑点;")
    print("     真实可行性需生产回测 (rolling_backtest with HL fee) 复核。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
