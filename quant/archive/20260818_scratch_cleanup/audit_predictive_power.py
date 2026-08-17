# -*- coding: utf-8 -*-
"""
预测力审计: dual_mode_1h v2.0 (SNDK/SPCX)
直接调用冻结信号函数 build_dual_mode_opening_signal (hold_hours=1 提取事件 bar),
衡量信号后 1/2/3H 方向性收益 + MFE/MAE + 动态止损命中, 与同时段无差别入场基线对比。
"""
import sys
import sqlite3
import numpy as np
import pandas as pd

sys.path.insert(0, r"D:\XNLH\quant\trading")
from signal_builder import build_dual_mode_opening_signal

DB = r"D:\XNLH\data\semiconductor_data.db"
SYMBOLS = sys.argv[1:] or ["SNDK", "SPCX"]
EMA_WARMUP_BARS = 50          # 丢弃每标的前 N 根 (EMA9/21 未收敛, 与实盘喂 200 根口径对齐)
HOLD_HOURS = 3                # v2.0 冻结持仓 3h


def load(sym):
    con = sqlite3.connect(DB)
    df = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol=?",
                     con, params=[sym])
    con.close()
    df["symbol"] = sym
    return df


def tag_mode(row, prev, range_high, range_low):
    wick, body = 0.38, 0.55
    bull_sweep = ((row.lower_wick_ratio > wick or prev.lower_wick_ratio > wick)
                  and row.close > row.ema_21 and row.close > row.open)
    bear_sweep = ((row.upper_wick_ratio > wick or prev.upper_wick_ratio > wick)
                  and row.close < row.ema_21 and row.close < row.open)
    bull_break = (row.close > range_high and row.body_ratio > body
                  and row.close > row.ema_9 and row.close > row.open)
    bear_break = (row.close < range_low and row.body_ratio > body
                  and row.close < row.ema_9 and row.close < row.open)
    if bull_sweep and bull_break:
        return "A+B", 1
    if bear_sweep and bear_break:
        return "A+B", -1
    if bull_sweep:
        return "A", 1
    if bear_sweep:
        return "A", -1
    if bull_break:
        return "B", 1
    if bear_break:
        return "B", -1
    return None, 0


def extract_events(sym):
    raw = load(sym)
    out = build_dual_mode_opening_signal(sym, raw, hold_hours=1)  # 1 = 只标事件 bar 本身
    out = out.reset_index(drop=True)
    # 复算每日开盘区间 (美股时段 13 UTC 首根 bar 的 high/low), 与信号函数口径一致
    day_range = {}
    for cur_date in out.date_utc.unique():
        day = out[(out.date_utc == cur_date) & (out.hour_utc.isin(range(13, 21)))]
        if len(day) >= 2:
            day_range[cur_date] = (day.iloc[0].high, day.iloc[0].low)

    events = []
    for idx in out.index[out.signal != 0]:
        if idx < EMA_WARMUP_BARS:
            continue
        row, prev = out.loc[idx], out.loc[idx - 1]
        rh, rl = day_range.get(row.date_utc, (np.nan, np.nan))
        mode, dirn = tag_mode(row, prev, rh, rl)
        if dirn == 0 or dirn != row.signal:
            continue
        entry_idx = idx + 1                       # 回测口径: 信号 bar 下一根 open 入场
        if entry_idx >= len(out):
            continue
        e = out.loc[entry_idx]
        if e.date_utc != row.date_utc or e.hour_utc >= 20:   # EOD 后不入
            continue
        entry = e.open
        # 持仓窗: entry bar 起 3 根, 不越过当日 20:00
        win = []
        for j in range(entry_idx, entry_idx + HOLD_HOURS):
            if j >= len(out):
                break
            b = out.loc[j]
            if b.date_utc != row.date_utc or b.hour_utc >= 20:
                break
            win.append(b)
        if not win:
            continue
        d = row.signal
        rets = {}
        for k, b in enumerate(win, 1):
            rets[k] = d * (b.close / entry - 1)
        mfe = max(max(d * (b.high / entry - 1), 0) for b in win)
        mae = min(min(d * (b.low / entry - 1), 0) for b in win)
        sl = row.sl_price
        sl_hit = any((b.low <= sl) if d == 1 else (b.high >= sl) for b in win)
        events.append({
            "sym": sym, "date": row.date_utc, "hour": int(row.hour_utc),
            "dir": d, "mode": mode, "entry": entry, "sl": sl,
            "ret_1h": rets.get(1, np.nan), "ret_2h": rets.get(2, np.nan),
            "ret_3h": rets.get(len(win)), "n_hold": len(win),
            "mfe": mfe, "mae": mae, "sl_hit": sl_hit,
        })
    return pd.DataFrame(events), out


def baseline(out, sym):
    """同口径基线: 所有工作日 15:00 UTC 无差别入场 (信号窗 14-16 之后的自然入场时点), 3H 窗。"""
    rows = []
    eligible = out[(out.hour_utc == 15) & (out.date_utc.map(lambda d: d.weekday() < 5))]
    for idx in eligible.index:
        if idx < EMA_WARMUP_BARS:
            continue
        row = out.loc[idx]
        win = []
        for j in range(idx, idx + HOLD_HOURS):
            if j >= len(out):
                break
            b = out.loc[j]
            if b.date_utc != row.date_utc or b.hour_utc >= 20:
                break
            win.append(b)
        if not win:
            continue
        entry = row.open
        rows.append({"date": row.date_utc,
                     "long_3h": win[-1].close / entry - 1,
                     "short_3h": entry / win[-1].close - 1})
    return pd.DataFrame(rows)


def stat(x):
    x = pd.Series(x).dropna()
    if len(x) == 0:
        return dict(n=0)
    t = x.mean() / (x.std(ddof=1) / np.sqrt(len(x))) if len(x) > 1 else np.nan
    return dict(n=len(x), hit=f"{(x > 0).mean():.0%}", mean=f"{x.mean():+.3%}",
                med=f"{x.median():+.3%}", t=f"{t:.2f}" if not np.isnan(t) else "na")


if __name__ == "__main__":
    for sym in SYMBOLS:
        ev, out = extract_events(sym)
        bl = baseline(out, sym)
        print(f"\n{'='*70}\n{sym}  事件数 {len(ev)}  (基线窗口数 {len(bl)})")
        if len(ev):
            print("\n[信号事件 — 3H 方向性收益] 按 方向×模态:")
            for (d, m), g in ev.groupby(["dir", "mode"]):
                s = stat(g.ret_3h)
                print(f"  dir={'多' if d==1 else '空'} mode={m:<3} n={s['n']:<3} 胜率={s.get('hit','-'):<4} "
                      f"均值={s.get('mean','-'):<9} 中位={s.get('med','-'):<9} t={s.get('t','-')}")
            print("\n[全部事件合并] 分持有期:")
            for col, lab in [("ret_1h", "1H"), ("ret_2h", "2H"), ("ret_3h", "3H")]:
                s = stat(ev[col])
                print(f"  {lab}: n={s['n']:<3} 胜率={s.get('hit','-'):<4} 均值={s.get('mean','-'):<9} "
                      f"中位={s.get('med','-'):<9} t={s.get('t','-')}")
            s = stat(ev.ret_3h)
            # 漂移基线: 若无脑按事件的方向构成入场
            w_long = (ev.dir == 1).mean()
            drift = w_long * bl.long_3h.mean() + (1 - w_long) * bl.short_3h.mean()
            print(f"\n  MFE 均值 {ev.mfe.mean():+.3%} / 中位 {ev.mfe.median():+.3%}")
            print(f"  MAE 均值 {ev.mae.mean():+.3%} / 中位 {ev.mae.median():+.3%}")
            print(f"  动态止损 3H 内被打率: {ev.sl_hit.mean():.0%}  (其中 MAE<=-3% 即触硬止损: {(ev.mae<=-0.03).mean():.0%})")
            print(f"\n[基线对比] 同时段无差别入场 3H: 多头 {bl.long_3h.mean():+.3%} / 空头 {bl.short_3h.mean():+.3%}")
            print(f"  按事件方向构成加权漂移 = {drift:+.3%}  →  超额 (策略-漂移) ≈ {ev.ret_3h.mean()-drift:+.3%}")
            # 时间稳定性: 前后半段
            mid = ev.date.quantile(0.5)
            a, b = ev[ev.date <= mid], ev[ev.date > mid]
            print(f"\n[时间稳定性] 前半段 ({a.date.min()}~{a.date.max()}): n={len(a)} 均值 {a.ret_3h.mean():+.3%} 胜率 {(a.ret_3h>0).mean():.0%}")
            print(f"            后半段 ({b.date.min()}~{b.date.max()}): n={len(b)} 均值 {b.ret_3h.mean():+.3%} 胜率 {(b.ret_3h>0).mean():.0%}")
