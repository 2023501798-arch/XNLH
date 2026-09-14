#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 现货底仓 × 现役代理 组合账 (sleeve_portfolio_eval)
==============================================================
**回答**：加一块"长期资产现货底仓"，整体资金曲线的 Sharpe / MDD 会不会改善？

**为什么这题终于能算**：本轮此前所有组合分析都只有 7~9 个月样本。
这里用**两套现货数据**凑出 **~3 年重叠**：

```
现役代理:  alpha_os.ohlcv_us_1h  (89 标的 × 3 年 现货小时线)
           → build_dual_mode_opening_signal (物理同源) → 逐笔净收益
长期底仓:  alpha_os.ohlcv_us_1d  (87 标的 × 4.8 年 现货日线)
           → 月线 10 月均线过滤 + 月度再平衡的等权持有
```

⚠️ **口径声明（必读）**
  - 现役侧是**现货信号代理**：与生产物理同源，但**无 2x 杠杆 / 无 SLTP / 无选股**
    → 衡量的是**信号行为与相关性**，**不是**生产净值
  - 成本：现役逐笔扣 2.65bp（真实费率+市价价差）；底仓按换手扣（现货一次性）
  - 日收益的单位是**每笔/每日的千分比级收益**，不是账户级收益率（沿用本模块惯例）

用法:
  python quant/research/lindongbao/sleeve_portfolio_eval.py
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
_RESEARCH = _HERE.parent
_QUANT_DIR = _RESEARCH.parent
for _p in [str(_QUANT_DIR), str(_RESEARCH), str(_HERE)]:
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

from standby_eval import incumb_trades                         # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

INC_FEE_BP = 2.65          # 现役逐笔真实摩擦 (费率 1.15 + 市价价差 1.5)


def load_table(db, table, min_bars, with_volume=True):
    p = _QUANT_DIR / "data" / db
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    cols = "symbol, ts, open, high, low, close" + (", volume" if with_volume else "")
    df = pd.read_sql(f"SELECT {cols} FROM {table}", con)
    con.close()
    df["ts"] = pd.to_datetime(df["ts"])
    out = {}
    for sym, g in df.groupby("symbol"):
        if len(g) < min_bars:
            continue
        out[sym] = g.sort_values("ts").reset_index(drop=True)
    return out


def sleeve_daily(wide, sma_n):
    """月线在 sma_n 月均线之上才持有；月度再平衡；返回日级组合收益"""
    m = wide.resample("ME").last()
    sma = m.rolling(sma_n).mean()
    state_m = (m > sma).shift(1)                  # 月末 T 的状态(基于 T-1) → 用于 T 之后
    state = state_m.reindex(wide.index, method="ffill")
    dret = wide.pct_change()
    return dret.where(state).mean(axis=1).fillna(0.0)


def stats(s, ann=252):
    s = s.dropna()
    if len(s) < 30:
        return None
    m, sd = float(s.mean()), float(s.std())
    eq = pd.Series(np.insert((1 + s).cumprod().values, 0, 1.0))
    yrs = len(s) / ann
    return dict(mean_bp=m * 1e4, vol_bp=sd * 1e4,
                sharpe=m / (sd + 1e-12) * np.sqrt(ann),
                mdd=float((eq / eq.cummax() - 1).min()),
                cagr=float(eq.iloc[-1] ** (1 / max(yrs, 1e-9)) - 1),
                n=len(s))


def main():
    ap = argparse.ArgumentParser(description="现货底仓 × 现役代理 组合账")
    ap.add_argument("--db", default="alpha_os.db")
    ap.add_argument("--table-1h", default="ohlcv_us_1h",
                    help="现役侧数据表: ohlcv_us_1h(美股现货,3年) / ohlcv_1h(旧口径,9个月)")
    ap.add_argument("--sma", type=int, default=10, help="底仓趋势过滤(月)")
    ap.add_argument("--min-bars-1h", type=int, default=5000)
    ap.add_argument("--min-bars-1d", type=int, default=1000)
    args = ap.parse_args()

    print("=" * 100)
    print("凛冬堡 · 现货底仓 × 现役代理 组合账 (3 年样本)")
    print("=" * 100)

    # ---- 现役代理 (现货小时线) ----
    h1 = load_table(args.db, args.table_1h, args.min_bars_1h)
    it = incumb_trades(h1, 3)
    if it.empty:
        print("现役代理无成交")
        return 1
    it["date"] = pd.to_datetime(it["ts"]).dt.normalize()
    it["net"] = it["ret"] - INC_FEE_BP / 1e4
    inc = it.groupby("date")["net"].mean()
    if inc.index.tz is not None:
        inc.index = inc.index.tz_localize(None)
    print(f"\n【现役代理】现货小时线 | 标的 {len(h1)} | 逐笔 {len(it)} "
          f"| {inc.index.min().date()} → {inc.index.max().date()} ({len(inc)} 天)")

    # ---- 长期底仓 (现货日线) ----
    d1 = load_table(args.db, "ohlcv_us_1d", args.min_bars_1d, with_volume=False)
    wide = pd.DataFrame({s: g.set_index("ts")["close"] for s, g in d1.items()}).sort_index()
    if wide.index.tz is not None:
        wide.index = wide.index.tz_localize(None)
    wide = wide.loc[:, wide.notna().sum() >= args.min_bars_1d]
    slv = sleeve_daily(wide, args.sma)
    print(f"【长期底仓】现货日线 | 标的 {wide.shape[1]} | {args.sma}月线过滤 "
          f"| {wide.index.min().date()} → {wide.index.max().date()} ({len(wide)} 天)")

    # ---- 对齐 ----
    df = pd.DataFrame({"inc": inc, "slv": slv}).dropna()
    df = df.loc[df.index >= max(inc.index.min(), wide.index.min())]
    print(f"\n【重叠窗口】{df.index.min().date()} → {df.index.max().date()} "
          f"= {len(df)} 天 / {len(df) / 21:.1f} 个月")

    a, b = stats(df["inc"]), stats(df["slv"])
    corr = float(df["inc"].corr(df["slv"]))
    print(f"\n  现役代理: 日均 {a['mean_bp']:+.2f}bp | 波动 {a['vol_bp']:.0f}bp "
          f"| Sharpe {a['sharpe']:.2f} | MDD {a['mdd']:+.1%} | 年化 {a['cagr']:+.1%}")
    print(f"  长期底仓: 日均 {b['mean_bp']:+.2f}bp | 波动 {b['vol_bp']:.0f}bp "
          f"| Sharpe {b['sharpe']:.2f} | MDD {b['mdd']:+.1%} | 年化 {b['cagr']:+.1%}")
    print(f"  ⭐ 相关性: {corr:+.3f}")

    print("\n" + "=" * 100)
    print("配比网格 (w = 底仓权重, 其余给现役)")
    print("=" * 100)
    print(f"  {'底仓w':>6} {'日均bp':>9} {'波动bp':>9} {'Sharpe':>8} {'MDD':>9} "
          f"{'年化':>9} {'vs 纯现役':>10}")
    print("  " + "-" * 88)
    base = stats(df["inc"])
    rows = []
    for w in [0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0]:
        r = stats((1 - w) * df["inc"] + w * df["slv"])
        rows.append((w, r))
        tag = ""
        if w == 0:
            tag = "基准"
        else:
            tag = f"波 {(r['vol_bp'] / base['vol_bp'] - 1):+.0%} / " \
                  f"MDD {(r['mdd'] - base['mdd']):+.1%}"
        print(f"  {w:>6.0%} {r['mean_bp']:>+9.2f} {r['vol_bp']:>9.0f} "
              f"{r['sharpe']:>8.2f} {r['mdd']:>+8.1%} {r['cagr']:>+8.1%}   {tag}")

    best = max(rows, key=lambda x: x[1]["sharpe"])
    print("\n" + "=" * 100)
    print(f"  Sharpe 最优配比: 底仓 {best[0]:.0%} → Sharpe {best[1]['sharpe']:.2f} "
          f"(纯现役 {base['sharpe']:.2f}) | MDD {best[1]['mdd']:+.1%} "
          f"(纯现役 {base['mdd']:+.1%})")
    print("  ⚠️ 现役侧是现货信号代理(无 2x/无 SLTP/无选股) → 相关性可信, 绝对水平偏低")
    print("=" * 100)
    return 0


if __name__ == "__main__":
    sys.exit(main())
