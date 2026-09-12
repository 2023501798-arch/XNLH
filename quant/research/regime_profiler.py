#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Regime Profiler — 现役策略失效画像器 (后备因子研究 Gate 0)
==========================================================
定位: `quant/research/` 沙盒标准工具。回答"现役因子在什么环境下失效",
      为"后备因子 (Standby Factor)"的假设设计提供依据。

背景:
  目标是研究能在实盘因子失效 / 长期无法交易时插件替换的后备因子。
  因此第一步不是找因子, 而是精确刻画现役 `dual_mode_1h` 的失效条件 ——
  后备因子的价值在于"在现役逆风期能赚", 而非绝对强度。

方法:
  1. 全市场股票型标的 (alpha_os.db, bar>=2000) 逐个生成 dual_mode_1h 信号
  2. 识别每日实际入场点 (每日首次非零信号), 计算持有 hold_hours 的收益
  3. 用全市场等权日线打"市场状态"标签 (MARKET_TAGS 台账口径: 效率比 ER + 方向)
  4. 交叉分析: 市场状态 × 信号收益/胜率/触发频率
  5. 统计无效期: 无信号天数占比、连续亏损段

只读 alpha_os.db (mode=ro), 不写任何生产库。

用法:
  python quant/research/regime_profiler.py
  python quant/research/regime_profiler.py --symbols ARM,MRVL,NBIS,SAMSUNG,SNDK
  python quant/research/regime_profiler.py --hold 3 --report quant/reports/regime_profile.md
"""
import argparse
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
_QUANT_DIR = _HERE.parent
_PROJECT_DIR = _QUANT_DIR.parent
for p in [str(_QUANT_DIR), str(_PROJECT_DIR)]:
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)

from trading.signal_builder import build_dual_mode_opening_signal

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 数据源: 生产同源 = Hyperliquid L1 (2026-09-12 割接后)
DEFAULT_DB = _QUANT_DIR / "data" / "hyperliquid_1h.db"
ALT_DB = _QUANT_DIR / "data" / "alpha_os.db"   # 割接前 Binance 口径 (对照用)

# dual_mode_1h 的目标是股票/ETF 开盘形态, 排除加密/大宗/外汇
CRYPTO = {'BTC', 'ETH', 'SOL', 'BNB', 'DOGE', 'XRP', 'ADA', 'SUI', 'LINK',
          'NEAR', 'FIL', 'WLD', 'ZEC', 'ACE', '1000PEPE'}
COMMODITY = {'XAU', 'XAG', 'XPT', 'XPD', 'COPPER', 'NATGAS', 'CL', 'BRENTOIL',
             'GOLD', 'SILVER', 'PLATINUM', 'PALLADIUM', 'WTI', 'BRENT', 'NG', 'HG'}
FX = {'JPY', 'EUR', 'GBP', 'AUD', 'CAD', 'CHF', 'CNH', 'DXY'}


def load_symbols(conn, min_bars):
    """标的池: bar 数筛选 + 只保留股票/ETF。

    - Hyperliquid 库 (hyperliquid_1h.db): 传统资产带 'XYZ-' 前缀, 加密无前缀
      → 只保留 XYZ- 前缀, 再排除商品/外汇
    - Binance 库 (alpha_os.db): 无前缀区分 → 按 CRYPTO/COMMODITY/FX 清单排除
    """
    df = pd.read_sql(
        "SELECT symbol, COUNT(*) n FROM ohlcv_1h GROUP BY symbol", conn)
    df = df[df["n"] >= min_bars]
    syms = [str(s) for s in df["symbol"]]
    has_xyz = any(s.startswith("XYZ-") for s in syms)
    excl = CRYPTO | COMMODITY | FX
    out = []
    for s in syms:
        if has_xyz:
            if not s.startswith("XYZ-"):
                continue                 # HL 库: 无 XYZ- 前缀 = 加密, 排除
            base = s.replace("XYZ-", "")
        else:
            base = s.replace("USDT", "")
            if base in CRYPTO:
                continue
        if base in excl:
            continue
        out.append(s)
    return out


def load_ohlcv(conn, sym):
    return pd.read_sql(
        "SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h "
        "WHERE symbol=? ORDER BY ts", conn, params=[sym])


def collect(conn, syms, hold):
    """返回 (逐笔入场, 逐日行情)"""
    trade_rows, day_rows = [], []
    for i, sym in enumerate(syms, 1):
        df = load_ohlcv(conn, sym)
        if df.empty:
            continue
        d = build_dual_mode_opening_signal(sym, df)
        if d is None or d.empty:
            continue
        d["ts"] = pd.to_datetime(d["ts"])
        d = d[d["ts"].dt.dayofweek < 5]     # 排除周末 (生产不交易; 周末为低流动性漂移)
        d["date"] = d["ts"].dt.date
        d["hour"] = d["ts"].dt.hour

        # 每日行情聚合 (市场状态标签用)
        g = d.groupby("date")
        day = pd.DataFrame({
            "open": g["open"].first(),
            "close": g["close"].last(),
            "high": g["high"].max(),
            "low": g["low"].min(),
            "n": g["close"].size(),
            "n_sig": g["signal"].apply(lambda s: int((s != 0).sum())),
        })
        day = day[day["n"] >= 6]
        day["disp"] = (day["close"] - day["open"]) / (day["open"] + 1e-12)
        day["amp"] = (day["high"] - day["low"]) / (day["open"] + 1e-12)
        day["er"] = day["disp"].abs() / (day["amp"] + 1e-12)
        day["sym"] = sym
        day_rows.append(day.reset_index()[["date", "sym", "disp", "amp", "er", "n_sig"]])

        # 每日入场点 (首次非零信号) + 持有收益
        d = d.reset_index(drop=True)
        idx = list(d.index[d["signal"] != 0])
        seen, firsts = set(), []
        for k in idx:
            dt = d.loc[k, "date"]
            if dt not in seen:
                seen.add(dt)
                firsts.append(k)
        for k in firsts:
            sig = int(d.loc[k, "signal"])
            entry = d.loc[k, "close"]
            tgt = min(k + hold, len(d) - 1)
            ret = (d.loc[tgt, "close"] / entry - 1.0) * sig
            trade_rows.append({"date": d.loc[k, "date"], "sym": sym,
                               "signal": sig, "hour": int(d.loc[k, "hour"]),
                               "ret": ret})
        if i % 40 == 0:
            print(f"  ... {i}/{len(syms)}")
    return pd.DataFrame(trade_rows), pd.concat(day_rows, ignore_index=True)


def label_regime(er, disp):
    """MARKET_TAGS 台账口径派生 (效率比 + 方向)"""
    if er >= 0.45 and disp > 0:
        return "趋势上行"
    if er >= 0.45 and disp < -0.03:
        return "单边急跌"
    if er >= 0.45 and disp < 0:
        return "趋势下行"
    if er < 0.20:
        return "窄幅横盘"
    return "震荡反抽"


def load_breadth_state(db_path, dates):
    """复用 scripts/check_breadth.py 的门禁状态机, 生成每日 ON/OFF 序列。

    研究沙盒对生产脚本只读消费 (importlib 加载, 不修改、不反写)。
    返回 (DataFrame[date, gate], 门禁周期列表)。
    """
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "xnlh_check_breadth", str(_QUANT_DIR / "scripts" / "check_breadth.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    b, ref, _, _ = mod.load_breadth(str(db_path))
    if b.empty:
        return pd.DataFrame(columns=["date", "gate"]), []
    cycles = mod.scan_cycles(b, ref)
    rows = []
    for d in dates:
        d = pd.Timestamp(d).normalize()
        rows.append({"date": d, "gate": "ON" if mod.state_asof(cycles, d) else "OFF"})
    return pd.DataFrame(rows), cycles


def report(trades, days, syms_n, report_path=None, db_path=None):
    mkt = days.groupby("date").agg(disp=("disp", "mean"), er=("er", "mean")).reset_index()
    mkt["date"] = pd.to_datetime(mkt["date"])
    mkt["regime"] = [label_regime(r.er, r.disp) for r in mkt.itertuples()]
    trades["date"] = pd.to_datetime(trades["date"])
    t = trades.merge(mkt, on="date", how="left")

    out = []
    head = [
        "# dual_mode_1h 失效画像报告 (Gate 0)",
        "",
        f"- **标的池**: `{syms_n}` 个股票型标的 (alpha_os.db, bar>=2000)",
        f"- **入场样本**: `{len(t)}` 笔, 覆盖 `{t['date'].nunique()}` 天",
        f"- **信号源**: `build_dual_mode_opening_signal` (物理同源)",
        "- **市场状态口径**: 全市场等权日线, 效率比 ER = |位移|/振幅 + 方向",
        "",
        "## 1. 市场状态 × 信号绩效",
        "",
        "| 状态 | 天数 | 笔数 | 胜率 | 均值收益 | 中位 | 累计 | 每笔(bp) |",
        "|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|",
    ]
    out += head
    print("\n" + "=" * 86)
    print("【失效画像 1】市场状态 × dual_mode_1h 信号绩效")
    print("=" * 86)
    print(f"  {'状态':<10} {'天数':>5} {'笔数':>6} {'胜率':>7} {'均值收益':>10} "
          f"{'中位':>9} {'累计':>10} {'每笔bp':>8}")
    print("  " + "-" * 82)
    for reg in ["趋势上行", "趋势下行", "单边急跌", "震荡反抽", "窄幅横盘"]:
        sub = t[t["regime"] == reg]
        if sub.empty:
            continue
        n_day = int((mkt["regime"] == reg).sum())
        win = (sub["ret"] > 0).mean()
        print(f"  {reg:<10} {n_day:>5} {len(sub):>6} {win:>6.1%} "
              f"{sub['ret'].mean():>+10.4%} {sub['ret'].median():>+9.4%} "
              f"{sub['ret'].sum():>+10.2%} {sub['ret'].mean()*1e4:>+8.1f}")
        out.append(f"| `{reg}` | {n_day} | {len(sub)} | {win:.1%} | "
                   f"`{sub['ret'].mean():+.4%}` | `{sub['ret'].median():+.4%}` | "
                   f"`{sub['ret'].sum():+.2%}` | `{sub['ret'].mean()*1e4:+.1f}` |")
    tot = len(t)
    tw = (t["ret"] > 0).mean()
    print(f"  {'合计':<10} {len(mkt):>5} {tot:>6} {tw:>6.1%} "
          f"{t['ret'].mean():>+10.4%} {t['ret'].median():>+9.4%} "
          f"{t['ret'].sum():>+10.2%} {t['ret'].mean()*1e4:>+8.1f}")
    out.append(f"| **合计** | {len(mkt)} | {tot} | {tw:.1%} | "
               f"`{t['ret'].mean():+.4%}` | `{t['ret'].median():+.4%}` | "
               f"`{t['ret'].sum():+.2%}` | `{t['ret'].mean()*1e4:+.1f}` |")

    # 2. 无信号期
    print("\n" + "=" * 86)
    print("【失效画像 2】信号覆盖与无法交易期")
    print("=" * 86)
    traded = set(pd.to_datetime(trades["date"]).dt.date)
    mkt_days = set(mkt["date"].dt.date)
    dd = pd.DataFrame({"date": sorted(mkt_days)})
    dd["regime"] = dd["date"].map(dict(zip(mkt["date"].dt.date, mkt["regime"])))
    dd["has_sig"] = dd["date"].isin(traded)
    print(f"  有效交易日: {len(mkt_days)} 天")
    print(f"  有入场信号: {len(traded)} 天 ({len(traded)/max(len(mkt_days),1):.1%})")
    print(f"  完全无信号: {len(mkt_days)-len(traded)} 天 "
          f"({(len(mkt_days)-len(traded))/max(len(mkt_days),1):.1%})")
    print(f"\n  {'状态':<10} {'总天数':>7} {'无信号天':>8} {'无信号占比':>10}")
    print("  " + "-" * 44)
    out += ["", "## 2. 无法交易期 (无信号)", "",
            f"- **有信号天数**: `{len(traded)}` / `{len(mkt_days)}` "
            f"({len(traded)/max(len(mkt_days),1):.1%})",
            f"- **完全无信号**: `{len(mkt_days)-len(traded)}` 天 "
            f"({(len(mkt_days)-len(traded))/max(len(mkt_days),1):.1%})", "",
            "| 状态 | 总天数 | 无信号天 | 无信号占比 |",
            "|:---|:---:|:---:|:---:|"]
    for reg, sub in dd.groupby("regime"):
        ns = int((~sub["has_sig"]).sum())
        print(f"  {reg:<10} {len(sub):>7} {ns:>8} {(1-sub['has_sig'].mean()):>9.1%}")
        out.append(f"| `{reg}` | {len(sub)} | {ns} | {1-sub['has_sig'].mean():.1%} |")

    # 3. 连续亏损
    print("\n" + "=" * 86)
    print("【失效画像 3】连续亏损期 (按日聚合)")
    print("=" * 86)
    daily = t.groupby("date")["ret"].mean().sort_index()
    sign = (daily <= 0).astype(int)
    runs, cur, start, best, worst = [], 0, None, 0, (None, None)
    for dt, v in sign.items():
        if v == 1:
            if cur == 0:
                start = dt
            cur += 1
            if cur > best:
                best, worst = cur, (start, dt)
        else:
            if cur > 0:
                runs.append(cur)
            cur = 0
    if cur > 0:
        runs.append(cur)
    runs = np.array(runs) if runs else np.array([0])
    print(f"  亏损日: {int(sign.sum())} / {len(daily)} ({sign.mean():.1%})")
    print(f"  连续亏损段: {len(runs)} 段, 最长 {runs.max()} 天, 中位 {np.median(runs):.0f} 天")
    print(f"  连亏 >=3 天: {(runs>=3).sum()} 段 | >=5 天: {(runs>=5).sum()} 段")
    if worst[0] is not None:
        print(f"  最长连亏区间: {worst[0].date()} ~ {worst[1].date()} ({best} 天)")
    out += ["", "## 3. 连续亏损期", "",
            f"- **亏损日**: `{int(sign.sum())}` / `{len(daily)}` ({sign.mean():.1%})",
            f"- **连续亏损段**: `{len(runs)}` 段, 最长 `{runs.max()}` 天, "
            f"中位 `{np.median(runs):.0f}` 天",
            f"- **连亏 >=3 天**: `{(runs>=3).sum()}` 段 | **>=5 天**: `{(runs>=5).sum()}` 段"]
    if worst[0] is not None:
        out.append(f"- **最长连亏区间**: `{worst[0].date()} ~ {worst[1].date()}` ({best} 天)")

    # 4. 集中度
    print("\n" + "=" * 86)
    print("【失效画像 4】收益来源集中度")
    print("=" * 86)
    tot_sum = t["ret"].sum()
    by_reg = t.groupby("regime")["ret"].sum().sort_values(ascending=False)
    out += ["", "## 4. 收益来源集中度", "", "| 状态 | 累计贡献 | 占比 |", "|:---|:---:|:---:|"]
    for reg, v in by_reg.items():
        print(f"  {reg:<10} 累计 {v:>+9.2%}  占比 {v/tot_sum*100 if tot_sum else 0:>+7.1f}%")
        out.append(f"| `{reg}` | `{v:+.2%}` | `{v/tot_sum*100 if tot_sum else 0:+.1f}%` |")
    if len(by_reg):
        print(f"\n  剔除最赚状态 [{by_reg.index[0]}] -> 总收益 {tot_sum - by_reg.iloc[0]:+.2%}")
        out.append(f"\n- 剔除最赚状态 `{by_reg.index[0]}` 后总收益: "
                   f"`{tot_sum - by_reg.iloc[0]:+.2%}`")
    bs = t.groupby("sym")["ret"].sum().sort_values()
    print("\n  标的维度 贡献 bottom5 / top5:")
    out += ["", "| 标的(最差5) | 累计 |", "|:---|:---:|"]
    for s, v in bs.head(5).items():
        print(f"    {s:<12} {v:>+9.2%}")
        out.append(f"| `{s}` | `{v:+.2%}` |")
    out += ["", "| 标的(最好5) | 累计 |", "|:---|:---:|"]
    for s, v in bs.tail(5).items():
        print(f"    {s:<12} {v:>+9.2%}")
        out.append(f"| `{s}` | `{v:+.2%}` |")

    # --- 5. Breadth Gate 覆盖度 (能否拦截逆风期?) ---
    if db_path:
        print("\n" + "=" * 86)
        print("【失效画像 5】Breadth Gate 覆盖度 (门禁能否拦截逆风期?)")
        print("=" * 86)
        try:
            gs, cycles = load_breadth_state(db_path, mkt["date"].tolist())
        except Exception as e:
            print(f"  ⚠️ 门禁状态加载失败: {type(e).__name__}: {e}")
            gs, cycles = pd.DataFrame(columns=["date", "gate"]), []
        if gs.empty or gs["gate"].isna().all():
            print("  (门禁状态不可用, 跳过)")
        else:
            n_on = int((gs["gate"] == "ON").sum())
            print(f"  门禁历史触发: {len(cycles)} 轮")
            for c in cycles:
                r = c["resume"].date() if c["resume"] is not None else "持续中"
                print(f"    触发 {c['trigger'].date()} → 恢复 {r}  "
                      f"(最低 B={c['min_b']*100:.0f}%)")
            print(f"  门禁 ON 天数: {n_on} / {len(gs)} ({n_on/max(len(gs),1):.1%})")

            reg_col = mkt.set_index("date")["regime"]
            gv = gs.copy()
            gv["regime"] = gv["date"].map(reg_col)
            print(f"\n  {'状态':<10} {'总天数':>7} {'GateON天':>9} {'覆盖率':>8}")
            print("  " + "-" * 42)
            out += ["", "## 5. Breadth Gate 覆盖度", "",
                    f"- **门禁触发轮次**: `{len(cycles)}`",
                    f"- **门禁 ON 天数**: `{n_on}` / `{len(gs)}` "
                    f"({n_on/max(len(gs),1):.1%})", "",
                    "| 状态 | 总天数 | GateON天 | 覆盖率 |",
                    "|:---|:---:|:---:|:---:|"]
            for reg in ["震荡反抽", "窄幅横盘", "趋势上行", "趋势下行", "单边急跌"]:
                sub = gv[gv["regime"] == reg]
                if sub.empty:
                    continue
                on = int((sub["gate"] == "ON").sum())
                print(f"  {reg:<10} {len(sub):>7} {on:>9} {on/max(len(sub),1):>7.1%}")
                out.append(f"| `{reg}` | {len(sub)} | {on} | "
                           f"{on/max(len(sub),1):.1%} |")

            t2 = t.merge(gs, on="date", how="left")
            print(f"\n  {'门禁':<6} {'笔数':>6} {'胜率':>7} {'均值':>10} "
                  f"{'中位':>10} {'每笔bp':>8}")
            print("  " + "-" * 52)
            out += ["", "| 门禁 | 笔数 | 胜率 | 均值 | 中位 | 每笔(bp) |",
                    "|:---|:---:|:---:|:---:|:---:|:---:|"]
            for g in ["ON", "OFF"]:
                s = t2[t2["gate"] == g]
                if s.empty:
                    continue
                print(f"  {g:<6} {len(s):>6} {(s['ret']>0).mean():>6.1%} "
                      f"{s['ret'].mean():>+10.4%} {s['ret'].median():>+10.4%} "
                      f"{s['ret'].mean()*1e4:>+8.1f}")
                out.append(f"| `{g}` | {len(s)} | {(s['ret']>0).mean():.1%} | "
                           f"`{s['ret'].mean():+.4%}` | `{s['ret'].median():+.4%}` | "
                           f"`{s['ret'].mean()*1e4:+.1f}` |")

            # Gate ON 期间的状态细分: 崩盘期的伤害到底来自哪类日子?
            print(f"\n  【Gate ON 期间状态细分】崩盘期亏损来源分解:")
            on = t2[t2["gate"] == "ON"]
            print(f"  {'状态':<10} {'笔数':>6} {'胜率':>7} {'均值':>10} "
                  f"{'中位':>10} {'每笔bp':>8} {'占ON笔数':>9}")
            print("  " + "-" * 68)
            out += ["", "### Gate ON 期间状态细分 (崩盘期亏损来源)", "",
                    "| 状态 | 笔数 | 胜率 | 均值 | 中位 | 每笔(bp) | 占ON笔数 |",
                    "|:---|:---:|:---:|:---:|:---:|:---:|:---:|"]
            for reg in ["震荡反抽", "趋势上行", "趋势下行", "单边急跌", "窄幅横盘"]:
                s = on[on["regime"] == reg]
                if s.empty:
                    continue
                print(f"  {reg:<10} {len(s):>6} {(s['ret']>0).mean():>6.1%} "
                      f"{s['ret'].mean():>+10.4%} {s['ret'].median():>+10.4%} "
                      f"{s['ret'].mean()*1e4:>+8.1f} {len(s)/max(len(on),1):>8.1%}")
                out.append(f"| `{reg}` | {len(s)} | {(s['ret']>0).mean():.1%} | "
                           f"`{s['ret'].mean():+.4%}` | `{s['ret'].median():+.4%}` | "
                           f"`{s['ret'].mean()*1e4:+.1f}` | "
                           f"{len(s)/max(len(on),1):.1%} |")

    if report_path:
        p = Path(report_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(out), encoding="utf-8")
        print(f"\n📄 报告已导出: {p}")


def main():
    ap = argparse.ArgumentParser(description="现役策略失效画像器 (Gate 0)")
    ap.add_argument("--db", type=str, default=str(DEFAULT_DB))
    ap.add_argument("--symbols", type=str, default=None,
                    help="限定标的 (逗号分隔); 默认全市场股票型")
    ap.add_argument("--hold", type=int, default=3, help="持有小时数 (默认 3)")
    ap.add_argument("--min-bars", type=int, default=2000)
    ap.add_argument("--report", type=str, default=None)
    args = ap.parse_args()

    db = Path(args.db)
    if not db.exists():
        print(f"❌ 数据库不存在: {db}")
        sys.exit(1)

    print("🔬 XNLH Regime Profiler — 现役策略失效画像 (Gate 0)")
    print(f"  数据源: {db}")
    print(f"  持有周期: {args.hold} 小时")

    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        if args.symbols:
            syms = [s.strip() for s in args.symbols.split(",") if s.strip()]
        else:
            syms = load_symbols(conn, args.min_bars)
        print(f"  标的: {len(syms)} 个")
        trades, days = collect(conn, syms, args.hold)
    finally:
        conn.close()

    if trades.empty:
        print("❌ 无样本")
        sys.exit(1)
    print(f"\n入场样本: {len(trades)} 笔, 覆盖 {trades['date'].nunique()} 天")
    report(trades, days, len(syms), args.report, db)


if __name__ == "__main__":
    main()
