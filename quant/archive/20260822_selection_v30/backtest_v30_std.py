# -*- coding: utf-8 -*-
"""
v3.0 (5D Macro Sector Swing) 回测 — 标准引擎版 (SLTPEngine)
=============================================================
执行层全部使用项目标准回测引擎 backtest/engine.py:SLTPEngine (CLAUDE.md 铁律),
本文件不自研任何成交/止损/费用逻辑, 仅负责:
  1. 信号生成: v3.0 选股逻辑 (与 backtest_v30_portfolio.py 完全同源, 逐行复用)
  2. 信号桥接: 每日选股结果 → 引擎的 signal/pos_weights 接口
  3. 组合聚合: 薄账本 (现金约束 + 行业上限 + 逐日 MTM), 成交价全部取自引擎 trades

v3.0 参数 → 引擎参数映射:
  trailing_sl 3.5%  → trailing_sl=0.035 (峰值=入场价+已完成bar高点, 单向棘轮)
  fixed_sl 5%       → fixed_sl=0.05 (含 same-bar 与跳空穿透惩罚)
  5D 超时           → 信号 span 5 bar (signal_exit 于第6根bar开盘, 引擎原生 max_hold 语义冲突故用信号实现)
  费率 0.07%+滑点0.03% → fee_taker/maker=0.0007 + slippage=0.0003, 止损腿滑点×3
  funding 0.01%/8h  → funding_rate_per_8h=0.0001 (bar_hours=24, 引擎按 00/08/16 UTC 结算点计提)

已知引擎口径差异 (相对自研版, 均为引擎更规范):
  - 入场 bar 仅硬止损防守 (引擎 same-bar 语义; 自研版入场日即用 trail)
  - 超时出场在第 6 根 bar 开盘 (引擎 timeout 语义; 自研版第 5 根收盘)
  - 同标的 5 日内重选信号自动去重 (引擎 reentry_block; 自研版会开第二仓)
"""

import os
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, r'd:\XNLH\quant')
os.environ['XNLH_DATA_DIR'] = r'd:\XNLH\quant\data'

from backtest.engine import SLTPEngine
from backtest_v30_portfolio import load_all

# ===== v3.0 参数 (与 backtest_v30_portfolio.py 一致) =====
GAP_DIRECT = 0.005
GAP_CANCEL = 0.03
GAP_MIN_SIGNAL = 0.002
ATR_MIN, ATR_MAX = 1.5, 9.5
LADDER = [0.40, 0.30, 0.20, 0.05, 0.05]
SECTOR_CAP = 0.40
DUST = 0.02

ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.035, take_profit=0, max_hold=0,
    pos_size=0.40, fee_taker=0.0007, fee_maker=0.0007, slippage=0.0003,
    stop_slippage_mult=3.0, funding_rate_per_8h=0.0001, bar_hours=24,
    bars_per_year=252, leverage=1.0, reentry_block=True)


def generate_daily_picks(piv, sectors, tradable, start, end, universe):
    """v3.0 选股逻辑 — 与 backtest_v30_portfolio.py 逐行同源 (零前视: D-1 特征 + D 开盘 gap)"""
    close = piv['close']
    dates_all = close.index
    dates = dates_all[(dates_all >= start) & (dates_all <= end)]
    ema20_all = close.apply(lambda s: s.ewm(span=20, adjust=False).mean())
    tr = pd.concat([(piv['high'] - piv['low']),
                    (piv['high'] - close.shift(1)).abs(),
                    (piv['low'] - close.shift(1)).abs()]).groupby(level=0).max()
    atr_pct_all = tr.rolling(20).mean() / close * 100
    allowed = tradable if universe == 'binance' else set(close.columns)
    sector_of = {}
    for sid, sec in sectors.items():
        for m in sec['members']:
            sector_of[m] = sid

    picks_by_day, gate_open, signal_days = {}, 0, 0
    for d in dates:
        idx = dates_all.get_loc(d)
        if idx < 25:
            continue
        prev_close_row = close.iloc[idx - 1]
        o_row = piv['open'].iloc[idx]
        qqq_close = float(prev_close_row.get('QQQ', np.nan))
        qqq_ema = float(ema20_all['QQQ'].iloc[idx - 1])
        if not (qqq_close == qqq_close and qqq_ema == qqq_ema and qqq_close > qqq_ema):
            continue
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
                scored.append({'sym': sym, 'score': score, 'gap': gap, 'sector': sector_of[sym]})
        if scored:
            signal_days += 1
            scored.sort(key=lambda x: x['score'], reverse=True)
            picks_by_day[d] = [{**pk, 'w': LADDER[rank]} for rank, pk in enumerate(scored[:5])]
    return picks_by_day, gate_open, signal_days


def run_std(start='2024-08-01', end='2026-08-18', universe='binance', midgap='enter', label=''):
    piv, sectors, tradable = load_all()
    close = piv['close']
    dates_all = close.index
    picks_by_day, gate_open, signal_days = generate_daily_picks(
        piv, sectors, tradable, start, end, universe)
    dates = dates_all[(dates_all >= start) & (dates_all <= end)]

    # ---- 1. 每标的跑标准引擎 ----
    syms = sorted({p['sym'] for dps in picks_by_day.values() for p in dps})
    trades_map = {}       # (sym, entry_date) -> {trade, exit_date, hold}
    for sym in syms:
        df_sym = pd.DataFrame({'open': piv['open'][sym], 'high': piv['high'][sym],
                               'low': piv['low'][sym], 'close': piv['close'][sym]}).dropna()
        n = len(df_sym)
        if n < 30:
            continue
        signal = pd.Series(0, index=df_sym.index, dtype=int)
        pw = pd.Series(np.nan, index=df_sym.index)
        last_span_end = -1
        for d in sorted(picks_by_day.keys()):
            if d not in df_sym.index:
                continue
            pk = next((p for p in picks_by_day[d] if p['sym'] == sym), None)
            if pk is None:
                continue
            loc = df_sym.index.get_loc(d)
            if loc < 1 or loc - 1 <= last_span_end + 1:
                continue    # span间强制隔一个0-bar: 防相邻span无缝拼接使signal永不归零 (5D超时失效/持仓失控)
            end_loc = min(loc + 3, n - 1)     # 信号span 5bar → 第6bar开盘 signal_exit (5D超时)
            signal.iloc[loc - 1: end_loc + 1] = 1
            pw.iloc[loc - 1] = pk['w']
            last_span_end = end_loc
        if int(signal.sum()) == 0:
            continue
        eng = SLTPEngine(**ENGINE_PARAMS)
        _stats, trades, _eq = eng.run(df_sym, signal, pos_weights=pw)
        for t in trades:
            entry_d = df_sym.index[t['entry_idx']]
            trades_map[(sym, entry_d)] = {
                'trade': t, 'exit_date': df_sym.index[t['exit_idx']],
                'hold': t['exit_idx'] - t['entry_idx'] + 1}

    # ---- 2. 组合薄账本 (现金约束 + 行业上限 + 逐日MTM; 成交全部来自引擎 trades) ----
    cash, equity_prev = 1.0, 1.0
    positions, funded, eq_curve = [], [], []
    for d in dates:
        still = []
        for p in positions:
            if p['tm']['exit_date'] == d:
                cash += p['notional'] * (1.0 + p['tm']['trade']['net_return'])
                funded.append({'sym': p['sym'], 'date': p['entry_date'], 'w': p['notional'],
                               'ret': p['tm']['trade']['net_return'],
                               'reason': p['tm']['trade']['exit_type'],
                               'hold': p['tm']['hold']})
            else:
                still.append(p)
        positions = still

        sec_expo = {}
        for p in positions:
            sec_expo[p['sector']] = sec_expo.get(p['sector'], 0) + p['notional']
        for pk in picks_by_day.get(d, []):
            w, sec = pk['w'], pk['sector']
            if sec_expo.get(sec, 0) + w * equity_prev > SECTOR_CAP * equity_prev + 1e-9:
                continue
            if pk['gap'] >= GAP_CANCEL:                     # AntiTrap 第三阶
                continue
            if pk['gap'] > GAP_DIRECT and midgap == 'skip':  # 双界夹逼
                continue
            tm = trades_map.get((pk['sym'], d))
            if tm is None:
                continue
            deploy = min(w * equity_prev, cash)
            if deploy < DUST * equity_prev:
                continue
            cash -= deploy
            if tm['exit_date'] == d:    # 引擎同bar止损单: 当日往返立即结算, 严禁当活仓挂MTM (死单浮盈bug)
                cash += deploy * (1.0 + tm['trade']['net_return'])
                funded.append({'sym': pk['sym'], 'date': d, 'w': deploy,
                               'ret': tm['trade']['net_return'],
                               'reason': tm['trade']['exit_type'], 'hold': 1})
                continue
            positions.append({'sym': pk['sym'], 'notional': deploy, 'sector': sec,
                              'entry_date': d, 'tm': tm, 'last_px': tm['trade']['entry_price']})
            sec_expo[sec] = sec_expo.get(sec, 0) + deploy

        mtm = 0.0
        for p in positions:
            c = close.at[d, p['sym']] if p['sym'] in close.columns else np.nan
            if c == c:
                p['last_px'] = float(c)
            mtm += p['notional'] * (p['last_px'] / p['tm']['trade']['entry_price'])
        eq = cash + mtm
        eq_curve.append(eq)
        equity_prev = eq

    # ---- 3. 统计 ----
    if not eq_curve:
        print(f"\n[{label}] 无数据")
        return None
    eq = pd.Series(eq_curve, index=dates)
    total = float(eq.iloc[-1] - 1)
    peak = eq.cummax()
    mdd = float(((eq - peak) / peak).min())
    dr = eq.pct_change().dropna()
    sharpe = float(dr.mean() / dr.std() * np.sqrt(252)) if float(dr.std()) > 0 else float('nan')
    rets = np.array([t['ret'] for t in funded])
    wins, losses = rets[rets > 0], rets[rets <= 0]
    pl = float(wins.mean() / abs(losses.mean())) if len(losses) and losses.mean() != 0 else float('nan')
    holds = np.array([t['hold'] for t in funded])
    reasons = {}
    for t in funded:
        r = 'timeout_5d' if t['reason'] == 'signal_exit' else t['reason']
        reasons[r] = reasons.get(r, 0) + 1

    print(f"\n{'='*78}")
    print(f"[{label}] {dates[0].date()} ~ {dates[-1].date()} | universe={universe} | midgap={midgap}")
    print(f"{'='*78}")
    print(f"  总收益: {total:+.2%}   Sharpe(日频): {sharpe:.2f}   MDD(逐日MTM): {mdd:.1%}")
    print(f"  成交: {len(funded)} 笔 (期末未平 {len(positions)}) | 信号日 {signal_days} "
          f"(宏观门开 {gate_open} 天)")
    if len(funded):
        print(f"  胜率: {(rets > 0).mean():.1%}   盈亏比: {pl:.2f}   单笔均值 {rets.mean():+.2%}"
              f"  (最好 {rets.max():+.1%} / 最差 {rets.min():+.1%})")
        print(f"  平均持仓: {holds.mean():.1f} 天   出场分布: "
              + " | ".join(f"{k}={v}" for k, v in sorted(reasons.items())))
    return {'total': total, 'sharpe': sharpe, 'mdd': mdd,
            'win': float((rets > 0).mean()) if len(funded) else float('nan'),
            'pl': pl, 'hold': float(holds.mean()) if len(funded) else float('nan'),
            'n': len(funded)}


if __name__ == '__main__':
    print(">>> 标准引擎版 (SLTPEngine 执行, 选股与 backtest_v30_portfolio 完全同源) <<<")
    run_std(start='2024-08-01', end='2026-08-18', universe='binance', midgap='enter',
            label='A: 2年 / 币安池 / 中档gap进 (乐观界)')
    run_std(start='2024-08-01', end='2026-08-18', universe='binance', midgap='skip',
            label='B: 2年 / 币安池 / 中档gap不进 (保守界)')
    run_std(start='2024-08-01', end='2026-08-18', universe='full', midgap='enter',
            label='C: 2年 / 全94池 / 中档gap进')
    run_std(start='2022-01-01', end='2023-12-31', universe='binance', midgap='enter',
            label='D: 2022熊市+2023复苏 / 币安池 / 中档gap进')
    run_std(start='2022-01-01', end='2023-12-31', universe='binance', midgap='skip',
            label='E: 2022熊市+2023复苏 / 币安池 / 中档gap不进')
