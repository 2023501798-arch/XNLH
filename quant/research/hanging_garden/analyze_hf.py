#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
空中花园 · 高频可行性初筛 (analyze_hf)
=======================================
读本沙盒 `_hf.db` 的 K 线, 回答一个问题:
**这个标的的分钟级波动, 够不够覆盖手续费地板?**

只读本地库, 零网络 I/O (README §二 第 6 条)。

四个指标:
  1. 波动率    —— 每 bar 收益标准差 (bp), 与手续费地板对比
  2. 自相关    —— lag-1..5 收益自相关。显著负 = 均值回归 (反转策略有戏)
  3. 有效价差  —— Corwin-Schultz (2012) 高低价估计量, 从 OHLC 反推买卖价差
  4. 反转净收益 —— 最朴素的规则 (上期跌则买/涨则卖, 持 1 bar) 毛收益 vs 扣费

⚠️ 口径声明 (必读):
  - 全部按**中价成交**假设 → 结果是**乐观上界**, 不是可交易收益 (README §一 判据 1)。
  - 4 的"反转规则"是**预设的单一规则**, 不是拟合出来的最优参数。
  - 无 L2 历史数据 → 无法直接测真实价差与逆向选择, 只能靠 Corwin-Schultz 估计。

用法:
    python3 quant/research/hanging_garden/analyze_hf.py --symbol SNDK --interval 1m
"""
import argparse
import math
import sqlite3
import statistics as st
import sys
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_DB = _HERE / "_hf.db"

# 费率地板 (bp)。来源: quant/hl/broker.py:95-96 + README §六 A
FEE_MAKER_RT = 2 * 0.0029 * 100      # 双边 maker: 0.58 bp
FEE_TAKER_RT = 2 * 0.0086 * 100      # 双边 taker: 1.72 bp
# 仅 xyz HIP-3 growth mode 适用; 主 DEX 加密永续是 5 倍 (README §六 A)

SESSIONS = {"US": (13, 20), "KR": (0, 7), "24_7": (0, 24)}


def load(db: Path, symbol: str, interval: str) -> list:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT ts_ms, open, high, low, close, volume, trades "
            "FROM candles WHERE symbol=? AND interval=? ORDER BY ts_ms",
            (symbol, interval)).fetchall()
    finally:
        con.close()
    return rows


def corwin_schultz(bars: list) -> tuple:
    """Corwin-Schultz (2012) 高低价价差估计量。

    对相邻两根 bar 逐对计算, 返回 (中位数, 均值, 有效样本数)。
    单位: 比例 (×10000 得 bp)。负估计按文献惯例置 0。
    """
    k = 3.0 - 2.0 * math.sqrt(2.0)
    ests = []
    for i in range(len(bars) - 1):
        h1, l1 = bars[i][2], bars[i][3]
        h2, l2 = bars[i + 1][2], bars[i + 1][3]
        if min(h1, l1, h2, l2) <= 0 or l1 <= 0 or l2 <= 0:
            continue
        if h1 < l1 or h2 < l2:
            continue
        b = math.log(h1 / l1) ** 2 + math.log(h2 / l2) ** 2
        h2b, l2b = max(h1, h2), min(l1, l2)
        if l2b <= 0 or h2b <= 0:
            continue
        g = math.log(h2b / l2b) ** 2
        alpha = ((math.sqrt(2 * b) - math.sqrt(b)) / k) - math.sqrt(g / k)
        s = 2 * (math.exp(alpha) - 1) / (1 + math.exp(alpha))
        ests.append(max(s, 0.0))
    if not ests:
        return (0.0, 0.0, 0)
    return (st.median(ests), st.mean(ests), len(ests))


def autocorr(xs: list, lag: int) -> float:
    n = len(xs)
    if n <= lag + 2:
        return float("nan")
    m = st.mean(xs)
    num = sum((xs[i] - m) * (xs[i + lag] - m) for i in range(n - lag))
    den = sum((x - m) ** 2 for x in xs)
    return num / den if den else float("nan")


def main() -> int:
    ap = argparse.ArgumentParser(description="高频可行性初筛 (只读本地库)")
    ap.add_argument("--symbol", default="SNDK")
    ap.add_argument("--interval", default="1m")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--session", default=None,
                    help="只分析某会话窗内的 bar: US / KR / all (默认 all)")
    args = ap.parse_args()

    db = Path(args.db)
    if not db.exists():
        print(f"FATAL: 本地库不存在 {db} — 先跑 fetch_hf.py")
        return 1

    rows = load(db, args.symbol.upper(), args.interval)
    if len(rows) < 50:
        print(f"FATAL: {args.symbol} {args.interval} 只有 {len(rows)} 条, 不够分析")
        return 1

    sess = args.session
    if sess and sess.upper() in SESSIONS:
        lo, hi = SESSIONS[sess.upper()]
        rows = [r for r in rows
                if lo <= datetime.fromtimestamp(r[0] / 1000, timezone.utc).hour < hi]

    t0 = datetime.fromtimestamp(rows[0][0] / 1000, timezone.utc)
    t1 = datetime.fromtimestamp(rows[-1][0] / 1000, timezone.utc)

    print("=" * 86)
    print(f"  空中花园 · 高频可行性初筛 — {args.symbol.upper()} @ {args.interval}"
          + (f" [会话 {sess}]" if sess else ""))
    print(f"  样本 {len(rows):,} 根 | {t0:%Y-%m-%d %H:%M} → {t1:%Y-%m-%d %H:%M} UTC "
          f"| 跨度 {(t1 - t0).total_seconds()/86400:.2f} 天")
    print("=" * 86)

    closes = [r[4] for r in rows]
    rets = [math.log(closes[i] / closes[i - 1]) * 10000.0
            for i in range(1, len(closes)) if closes[i - 1] > 0 and closes[i] > 0]
    if len(rets) < 40:
        print("FATAL: 有效收益样本不足")
        return 1

    sd = st.pstdev(rets)
    mad = st.median([abs(r) for r in rets])
    print()
    print("── 1. 波动率 ────────────────────────────────────────────────────────")
    print(f"  每 bar 收益标准差 σ        : {sd:>8.2f} bp")
    print(f"  每 bar |收益| 中位数        : {mad:>8.2f} bp")
    print(f"  单边手续费地板 (maker)      : {FEE_MAKER_RT/2:>8.2f} bp")
    print(f"  单边手续费地板 (taker)      : {FEE_TAKER_RT/2:>8.2f} bp")
    print(f"  → σ / 双边maker费           : {sd/FEE_MAKER_RT:>8.2f} 倍")
    print(f"  → σ / 双边taker费           : {sd/FEE_TAKER_RT:>8.2f} 倍")
    print("  判读: 倍数 <1 = 单期波动本身都盖不住手续费, 靠方向预测也无从谈起。")

    print()
    print("── 2. 收益自相关 (负 = 均值回归, 反转策略有戏) ──────────────────────")
    n = len(rets)
    print(f"  {'lag':<6}{'自相关':>10}{'±2σ 噪声带':>14}  判读")
    for lag in range(1, 6):
        ac = autocorr(rets, lag)
        band = 2.0 / math.sqrt(n)
        verdict = "显著负 ✅" if ac < -band else ("显著正" if ac > band else "噪声")
        print(f"  {lag:<6}{ac:>10.4f}{band:>14.4f}  {verdict}")

    print()
    print("── 3. 有效价差估计 (Corwin-Schultz 2012, 从高低价反推) ──────────────")
    med, mean, ne = corwin_schultz(rows)
    print(f"  估计有效价差 中位数        : {med*10000:>8.2f} bp")
    print(f"  估计有效价差 均值          : {mean*10000:>8.2f} bp")
    print(f"  有效样本对                 : {ne:>8,}")
    print(f"  对比: 双边 maker 费 {FEE_MAKER_RT:.2f} bp | 双边 taker 费 {FEE_TAKER_RT:.2f} bp")
    if med * 10000 > FEE_MAKER_RT:
        print("  → 估计价差 > 双边 maker 费: **做市有结构性空间** (未计逆向选择)")
    else:
        print("  → 估计价差 <= 双边 maker 费: 做市无空间")

    print()
    print("── 4. 最朴素反转规则 (上期跌→买 / 上期涨→卖, 持 1 bar) ─────────────")
    print("     ⚠️ 中价成交假设, 是乐观上界; 不是可交易收益")
    g = [(-1.0 if rets[i] > 0 else 1.0) * rets[i + 1]
         for i in range(len(rets) - 1)]
    gross = st.mean(g)
    gsd = st.pstdev(g)
    tstat = gross / (gsd / math.sqrt(len(g))) if gsd else 0.0
    win = sum(1 for x in g if x > 0) / len(g) * 100
    print(f"  笔数 {len(g):,} | 毛收益/笔 {gross:>7.3f} bp | t = {tstat:>6.2f} | "
          f"胜率 {win:.1f}%")
    print(f"  扣双边 maker 费 ({FEE_MAKER_RT:.2f} bp) 后净: {gross - FEE_MAKER_RT:>7.3f} bp")
    print(f"  扣双边 taker 费 ({FEE_TAKER_RT:.2f} bp) 后净: {gross - FEE_TAKER_RT:>7.3f} bp")
    print("  判读: 净为正且 |t|>2 才值得往下做; 否则连乐观上界都不成立。")

    print()
    print("── 5. 成交强度 ──────────────────────────────────────────────────────")
    tr = [r[6] for r in rows if r[6] is not None]
    if tr:
        print(f"  每 bar 成交笔数 中位数/均值 : {st.median(tr):,.0f} / {st.mean(tr):,.0f}")
        zero = sum(1 for x in tr if x == 0)
        print(f"  零成交 bar 占比             : {zero/len(tr)*100:.1f}%")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
