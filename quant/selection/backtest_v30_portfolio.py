# -*- coding: utf-8 -*-
"""
v3.0 (5D Macro Sector Swing) 组合级事件驱动回测 — 修正版引擎
=================================================================
替代 backtest_v30_daily.py 的快速版, 修复两处引擎缺陷:

缺陷1 (前视): 旧版中档 gap 的 15M 确认用当日收盘 gating 当日开盘入场。
  日线粒度无法无前视地建模 15M 确认 → 改为双界夹逼:
  midgap='enter' (乐观界: 全部进场) / midgap='skip' (保守界: 全部跳过)
缺陷2 (账本): 旧版按信号日全额记 PnL, 5D 持仓不占用资金, 连续信号日隐性
  满仓叠加 (虚增杠杆) → 本版双轨账本: 现金台账 + 持仓逐日 MTM, 新信号
  只能动用空闲资金, 净值/MDD/敞口全部为真实日频口径。

零前视: 选股特征全部 D-1; gap 用 D 开盘 vs D-1 收盘 (入场时点已知);
入场价 = D 开盘; 出场优先级 trail(3.5%) > hard(5%) > 5D 超时; 跳空按开盘价成交。
"""

import os
import sys
import json
import sqlite3
import pandas as pd
import numpy as np

sys.path.insert(0, r'd:\XNLH\quant')
os.environ['XNLH_DATA_DIR'] = r'd:\XNLH\quant\data'

US_DB = r'd:\XNLH\quant\data\us_market_100_universe.db'
B_DB = r'd:\XNLH\quant\data\market_universe_4m.db'
TAXONOMY = r'd:\XNLH\quant\data\expanded_100_taxonomy.json'

# ===== v3.0 参数清单 (原值) =====
TRAIL_PCT = 0.035
HARD_SL = 0.05
HOLD_DAYS = 5
GAP_DIRECT = 0.005
GAP_CANCEL = 0.03
GAP_MIN_SIGNAL = 0.002
ATR_MIN, ATR_MAX = 1.5, 9.5
LADDER = [0.40, 0.30, 0.20, 0.05, 0.05]
SECTOR_CAP = 0.40
DUST = 0.02
FEE_SIDE = 0.0010          # 0.07% 费 + 0.03% 滑点
FEE_STOP_SIDE = 0.0016     # 止损腿滑点×3


def load_all():
    con = sqlite3.connect(US_DB)
    df = pd.read_sql_query(
        "SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date", con)
    con.close()
    df['date'] = pd.to_datetime(df['date'])
    piv = {k: df.pivot(index='date', columns='ticker', values=v).sort_index()
           for k, v in [('open', 'open'), ('high', 'high'), ('low', 'low'),
                        ('close', 'close'), ('volume', 'volume')]}
    with open(TAXONOMY, encoding='utf-8') as f:
        tax = json.load(f)
    sectors = {}
    for sid, sec in tax['sectors'].items():
        members = [t['ticker'] if isinstance(t, dict) else t for t in sec.get('tickers', [])]
        members = [m for m in members if m]
        if members:
            sectors[sid] = {'name': sec.get('name', sid), 'members': members}
    con = sqlite3.connect(B_DB)
    have_1h = {r[0] for r in con.execute("SELECT DISTINCT symbol FROM ohlcv_1h").fetchall()}
    con.close()
    tradable = set()
    for sid, sec in tax['sectors'].items():
        for t in sec.get('tickers', []):
            if isinstance(t, dict) and t.get('binance_tradable') and t['ticker'] in have_1h:
                tradable.add(t['ticker'])
    return piv, sectors, tradable


def run(start='2024-08-01', end='2026-08-18', universe='binance', midgap='enter', label=''):
    piv, sectors, tradable = load_all()
    close = piv['close']
    dates_all = close.index
    dates = dates_all[(dates_all >= start) & (dates_all <= end)]
    tickers = list(close.columns)
    ema20_all = close.apply(lambda s: s.ewm(span=20, adjust=False).mean())
    tr = pd.concat([(piv['high'] - piv['low']),
                    (piv['high'] - close.shift(1)).abs(),
                    (piv['low'] - close.shift(1)).abs()]).groupby(level=0).max()
    atr_pct_all = tr.rolling(20).mean() / close * 100
    allowed = tradable if universe == 'binance' else set(tickers)
    sector_of = {}
    for sid, sec in sectors.items():
        for m in sec['members']:
            sector_of[m] = sid

    cash = 1.0
    positions = []
    trades = []
    eq_curve, expo_curve = [], []
    gate_open = signal_days = 0
    max_conc = 0
    equity_prev = 1.0

    for d in dates:
        idx = dates_all.get_loc(d)
        o_row = piv['open'].iloc[idx]
        h_row = piv['high'].iloc[idx]
        l_row = piv['low'].iloc[idx]
        c_row = close.iloc[idx]

        # ---------- 1. 出场 (trail > hard > 5D 超时) ----------
        still = []
        for p in positions:
            sym = p['sym']
            o, h, l, c = (o_row.get(sym, np.nan), h_row.get(sym, np.nan),
                          l_row.get(sym, np.nan), c_row.get(sym, np.nan))
            if not (o == o):        # 缺数据顺延
                still.append(p)
                continue
            trail_line = p['peak'] * (1 - TRAIL_PCT)
            hard_line = p['entry'] * (1 - HARD_SL)
            exit_px = reason = None
            stop_leg = False
            if idx > p['d0']:       # 跳空穿透按开盘价成交
                if o <= trail_line:
                    exit_px, reason, stop_leg = float(o), 'trail_stop', True
                elif o <= hard_line:
                    exit_px, reason, stop_leg = float(o), 'hard_stop', True
            if exit_px is None:
                if l <= trail_line:
                    exit_px, reason, stop_leg = float(trail_line), 'trail_stop', True
                elif l <= hard_line:
                    exit_px, reason, stop_leg = float(hard_line), 'hard_stop', True
            if exit_px is None:
                p['peak'] = max(p['peak'], float(h))
                if idx - p['d0'] >= HOLD_DAYS - 1:
                    exit_px, reason, stop_leg = float(c), 'timeout_5d', False
            if exit_px is not None:
                fee = FEE_STOP_SIDE if stop_leg else FEE_SIDE
                cash += p['notional'] * (exit_px / p['entry']) - fee * p['notional']
                trades.append({'sym': sym, 'date': d, 'w': p['notional'],
                               'ret': exit_px / p['entry'] - 1 - FEE_SIDE - fee,
                               'reason': reason, 'hold': idx - p['d0'] + 1})
            else:
                still.append(p)
        positions = still

        # ---------- 2. 选股与入场 (全部 D-1 特征 + D 开盘 gap) ----------
        if idx >= 25:
            prev_close_row = close.iloc[idx - 1]
            qqq_close = float(prev_close_row.get('QQQ', np.nan))
            qqq_ema = float(ema20_all['QQQ'].iloc[idx - 1])
            if qqq_close == qqq_close and qqq_ema == qqq_ema and qqq_close > qqq_ema:
                gate_open += 1
                c3 = close.iloc[idx - 4: idx]
                ret3d = c3.iloc[-1] / c3.iloc[0] - 1
                sector_scores = []
                for sid, sec in sectors.items():
                    mem = [m for m in sec['members'] if m in close.columns]
                    if len(mem) < 2:
                        continue
                    r3 = ret3d[mem].dropna()
                    if len(r3) < 2:
                        continue
                    breadth = float((r3 > 0).mean())
                    vol_now = float(piv['volume'][mem].iloc[idx - 1].sum())
                    vol_base = float(piv['volume'][mem].iloc[idx - 6: idx - 1].mean().sum())
                    vol_exp = vol_now / vol_base if vol_base > 0 else 1.0
                    score = 50 * float(r3.median()) * 100 + 60 * (breadth - 0.5) + 20 * min(vol_exp, 3)
                    sector_scores.append((sid, score))
                sector_scores.sort(key=lambda x: x[1], reverse=True)
                top_secs, n_allowed = set(), 0
                for sid, _ in sector_scores:
                    k = len([m for m in sectors[sid]['members'] if m in allowed])
                    if k:
                        top_secs.add(sid)
                        n_allowed += k
                    if n_allowed >= 5 or len(top_secs) >= 4:
                        break
                cands = [m for m in allowed if sector_of.get(m) in top_secs and m in close.columns]
                scored = []
                for sym in cands:
                    pc = float(prev_close_row.get(sym, np.nan))
                    op = float(o_row.get(sym, np.nan))
                    if not (pc == pc and op == op and pc > 0):
                        continue
                    gap = op / pc - 1
                    if gap < GAP_MIN_SIGNAL:
                        continue
                    e20 = float(ema20_all[sym].iloc[idx - 1])
                    if not (e20 == e20 and op > e20):
                        continue
                    atr_p = float(atr_pct_all[sym].iloc[idx - 1])
                    if not (atr_p == atr_p) or atr_p < ATR_MIN or atr_p > ATR_MAX:
                        continue
                    v_prev = float(piv['volume'][sym].iloc[idx - 1])
                    v_base = float(piv['volume'][sym].iloc[idx - 6: idx - 1].mean())
                    vol_surge = v_prev / v_base if v_base > 0 else 1.0
                    trend_d = (op / e20 - 1) * 100
                    score = gap * 100 * 0.35 + min(vol_surge, 4) * 0.875 + float(np.clip(trend_d, -2, 5)) * 0.15
                    if score > 0:
                        scored.append({'sym': sym, 'score': score, 'gap': gap,
                                       'sector': sector_of[sym]})
                if scored:
                    signal_days += 1
                    scored.sort(key=lambda x: x['score'], reverse=True)
                    picks = scored[:5]
                    sec_expo = {}
                    for p in positions:
                        sec_expo[p['sector']] = sec_expo.get(p['sector'], 0) + p['notional']
                    for rank, pk in enumerate(picks):
                        w = LADDER[rank]
                        sec = pk['sector']
                        if sec_expo.get(sec, 0) + w * equity_prev > SECTOR_CAP * equity_prev + 1e-9:
                            continue
                        if pk['gap'] >= GAP_CANCEL:            # AntiTrap 第三阶
                            continue
                        if pk['gap'] > GAP_DIRECT and midgap == 'skip':  # 双界夹逼
                            continue
                        deploy = min(w * equity_prev, cash / (1 + FEE_SIDE))
                        if deploy < DUST * equity_prev:
                            continue
                        sym = pk['sym']
                        o, h, l = float(o_row[sym]), float(h_row[sym]), float(l_row[sym])
                        cash -= deploy * (1 + FEE_SIDE)
                        trail_line = o * (1 - TRAIL_PCT)
                        hard_line = o * (1 - HARD_SL)
                        px = None
                        if l <= trail_line:
                            px, reason = trail_line, 'trail_stop'
                        elif l <= hard_line:
                            px, reason = hard_line, 'hard_stop'
                        if px is not None:      # 入场当日即触发
                            cash += deploy * (px / o) - FEE_STOP_SIDE * deploy
                            trades.append({'sym': sym, 'date': d, 'w': deploy,
                                           'ret': px / o - 1 - FEE_SIDE - FEE_STOP_SIDE,
                                           'reason': reason, 'hold': 1})
                        else:
                            positions.append({'sym': sym, 'entry': o, 'notional': deploy,
                                              'd0': idx, 'peak': max(o, h), 'sector': sec})
                            sec_expo[sec] = sec_expo.get(sec, 0) + deploy
                            max_conc = max(max_conc, len(positions))

        # ---------- 3. 逐日 MTM ----------
        mtm = 0.0
        for p in positions:
            c = c_row.get(p['sym'], np.nan)
            px = float(c) if c == c else p['entry']
            mtm += p['notional'] * (px / p['entry'])
        eq = cash + mtm
        eq_curve.append(eq)
        expo_curve.append(mtm / eq if eq > 0 else 0.0)
        equity_prev = eq

    # 期末强平 (数据末尾)
    if positions and len(dates):
        last = dates[-1]
        idx_last = dates_all.get_loc(last)
        c_row = close.iloc[idx_last]
        for p in positions:
            c = float(c_row.get(p['sym'], p['entry']))
            cash += p['notional'] * (c / p['entry']) - FEE_SIDE * p['notional']
            trades.append({'sym': p['sym'], 'date': last, 'w': p['notional'],
                           'ret': c / p['entry'] - 1 - 2 * FEE_SIDE,
                           'reason': 'data_end', 'hold': idx_last - p['d0'] + 1})
        positions = []
        eq_curve[-1] = cash

    # ---------- 统计 ----------
    if not trades:
        print(f"\n[{label}] 无成交")
        return None
    eq = pd.Series(eq_curve, index=dates)
    total = float(eq.iloc[-1] - 1)
    peak = eq.cummax()
    mdd = float(((eq - peak) / peak).min())
    daily_ret = eq.pct_change().dropna()
    sharpe = float(daily_ret.mean() / daily_ret.std() * np.sqrt(252)) if float(daily_ret.std()) > 0 else float('nan')
    rets = np.array([t['ret'] for t in trades])
    wins, losses = rets[rets > 0], rets[rets <= 0]
    pl_ratio = float(wins.mean() / abs(losses.mean())) if len(losses) and losses.mean() != 0 else float('nan')
    holds = np.array([t['hold'] for t in trades])
    reasons = {}
    for t in trades:
        reasons[t['reason']] = reasons.get(t['reason'], 0) + 1

    print(f"\n{'='*78}")
    print(f"[{label}] {dates[0].date()} ~ {dates[-1].date()} | universe={universe} | midgap={midgap}")
    print(f"{'='*78}")
    print(f"  总收益: {total:+.2%}   Sharpe(日频): {sharpe:.2f}   MDD(逐日MTM): {mdd:.1%}")
    print(f"  成交: {len(trades)} 笔 | 信号日 {signal_days} (宏观门开 {gate_open} 天) | 最大并发持仓 {max_conc}")
    print(f"  胜率: {(rets > 0).mean():.1%}   盈亏比: {pl_ratio:.2f}   单笔均值 {rets.mean():+.2%}"
          f"  (最好 {rets.max():+.1%} / 最差 {rets.min():+.1%})")
    print(f"  平均持仓: {holds.mean():.1f} 天   平均敞口: {np.mean(expo_curve):.0%}")
    print(f"  出场分布: " + " | ".join(f"{k}={v}" for k, v in sorted(reasons.items())))
    return {'total': total, 'sharpe': sharpe, 'mdd': mdd, 'win': float((rets > 0).mean()),
            'pl': pl_ratio, 'hold': float(holds.mean()), 'n': len(trades)}


if __name__ == '__main__':
    print(">>> 修正版组合级引擎 (双轨账本 + 资金占用约束 + 无前视) <<<")
    run(start='2024-08-01', end='2026-08-18', universe='binance', midgap='enter',
        label='A: 2年 / 币安池 / 中档gap进 (乐观界)')
    run(start='2024-08-01', end='2026-08-18', universe='binance', midgap='skip',
        label='B: 2年 / 币安池 / 中档gap不进 (保守界)')
    run(start='2024-08-01', end='2026-08-18', universe='full', midgap='enter',
        label='C: 2年 / 全94池 / 中档gap进')
    run(start='2022-01-01', end='2023-12-31', universe='binance', midgap='enter',
        label='D: 2022熊市+2023复苏 / 币安池 / 中档gap进')
    run(start='2022-01-01', end='2023-12-31', universe='binance', midgap='skip',
        label='E: 2022熊市+2023复苏 / 币安池 / 中档gap不进')
