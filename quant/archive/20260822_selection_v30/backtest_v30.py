# -*- coding: utf-8 -*-
"""
v3.0 (5D Macro Sector Swing) 回测引擎 — 修正参数版
====================================================
复用 v3.0 选股栈 (UniverseSelector 全流程, 与实盘同源), 执行层按修正方案模拟:

修正项 (相对设计图):
1. trail 3.5% → 5.0% (29 周实证: 3.5% 扫出 90.9% 持仓, Sharpe 0.40; 5% Sharpe 1.41)
2. funding 成本入模 (永续非现货, 按持仓时长计提)
3. Anti-Trap 三阶跳空过滤 (设计图原样): gap≤0.5% 直买 / 0.5-3% 等 15M 确认 / ≥3% 放弃

零前视: 选股用 NYSE_OPEN-31min 截断 (MarketCalendar 内建); 入场用开盘后 1H K 线。

数据边界 (诚实声明):
- 币安 1H 数据仅 2026-04-01 起 → 回测窗口 ~19 周 (~4.5 个月)
- 早于上市/无数据的标的自动不可选 (UniverseSelector 内建)
- <30 个信号样本 → 结果仅作方向参考, 不构成上线依据
"""

import os
import sys
import sqlite3
import pandas as pd
import numpy as np
from datetime import date, timedelta

sys.path.insert(0, r'd:\XNLH\quant')
os.environ['XNLH_DATA_DIR'] = r'd:\XNLH\quant\data'

from data.market_calendar import MarketCalendar
from selection.universe_selector import UniverseSelector

# ===== 修正后参数 =====
TRAIL_PCT = 0.05          # 移动止损 (修正: 3.5% → 5%)
HARD_STOP_PCT = 0.05      # 交易所原生硬止损 (设计图原值)
MAX_HOLD_DAYS = 5         # 5D 超时平仓 (设计图原值)
FEE_PER_SIDE = 0.0010     # P1 修复 (2026-08-22): 与 daily/portfolio/std 统一口径 = 0.07% 费 + 0.03% 滑点
FEE_STOP_SIDE = 0.0016    # 止损腿滑点×3 (同 daily/portfolio)
FUNDING_RATE_8H = 0.0001  # 资金费率 (0.01%/8h, 保守估计)
FUNDING_PER_DAY = FUNDING_RATE_8H * 3

GAP_DIRECT = 0.005        # ≤0.5% 直接买
GAP_ABANDON = 0.03        # ≥3% 放弃

US_DB = r'd:\XNLH\quant\data\us_market_100_universe.db'
B_DB = r'd:\XNLH\quant\data\market_universe_4m.db'


def load_1h() -> pd.DataFrame:
    con = sqlite3.connect(B_DB)
    df = pd.read_sql_query(
        "SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h ORDER BY ts", con)
    con.close()
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    return df


def simulate_position(sym_df: pd.DataFrame, entry_ts: pd.Timestamp, weights_ret: float,
                      trail: float, hard: float, max_days: int) -> dict:
    """从入场时刻起逐 1H bar 模拟: 移动止损(峰值回撤) / 硬止损 / 5D 超时。
    峰值含入场后所有 1H high; 跳空按 bar 开盘价成交; 同 bar 双触发止损优先。"""
    after = sym_df[sym_df['ts'] >= entry_ts].reset_index(drop=True)
    if after.empty:
        return None
    entry = float(after['open'].iloc[0])
    if pd.isna(entry) or entry <= 0:
        return None
    peak = entry
    deadline = entry_ts + pd.Timedelta(days=max_days)
    bars_held = 0
    exit_price = None
    exit_reason = None
    for i in range(len(after)):
        row = after.iloc[i]
        o, h, l = float(row['open']), float(row['high']), float(row['low'])
        if i > 0:
            if o <= entry * (1 - hard):
                exit_price, exit_reason = o, 'hard_stop'
            elif o <= peak * (1 - trail):
                exit_price, exit_reason = o, 'trail_stop'
        if exit_price is None:
            if l <= entry * (1 - hard):
                exit_price, exit_reason = entry * (1 - hard), 'hard_stop'
            elif l <= peak * (1 - trail):
                exit_price, exit_reason = peak * (1 - trail), 'trail_stop'
        bars_held += 1
        if exit_price is not None:
            break
        if h > peak:
            peak = h
        if row['ts'] >= deadline:
            exit_price, exit_reason = float(row['close']), 'timeout_5d'
            break
    if exit_price is None:
        exit_price, exit_reason = float(after['close'].iloc[-1]), 'data_end'
    gross = exit_price / entry - 1
    _exit_fee = FEE_STOP_SIDE if exit_reason in ('hard_stop', 'trail_stop') else FEE_PER_SIDE
    costs = FEE_PER_SIDE + _exit_fee + FUNDING_PER_DAY * (bars_held / 24.0)
    return {'ret': gross * weights_ret - costs * weights_ret, 'gross': gross,
            'reason': exit_reason, 'bars': bars_held, 'entry': entry, 'exit': exit_price}


def run_v30_backtest():
    print("=" * 78)
    print("  v3.0 5D Macro Sector Swing 回测 (修正参数: trail 5%, funding 入模)")
    print("=" * 78)
    sel = UniverseSelector(binance_db=B_DB, us_db=US_DB)
    df1h = load_1h()
    by_sym = {s: g.sort_values('ts').reset_index(drop=True)
              for s, g in df1h.groupby('symbol')}

    # 首个可用交易日 (1H 数据起点 + 预热)
    first = df1h['ts'].min() + pd.Timedelta(days=10)
    last = df1h['ts'].max() - pd.Timedelta(days=1)
    d = first.date()
    daily_records = []
    while d <= last.date():
        if d.weekday() >= 5:
            d += timedelta(days=1)
            continue
        r = sel.select_for_date(d)
        if r['status'] != 'QUALIFIED_TRADING_TARGETS' or not r['picks']:
            d += timedelta(days=1)
            continue

        sess = MarketCalendar.get_session_times_utc(d)
        open_utc = sess['utc_open']
        day_pnl = 0.0
        fills = []
        for p in r['picks']:
            sym = p['symbol']
            w = p.get('weight', 0.0)
            if w <= 0 or sym not in by_sym:
                continue
            sym_df = by_sym[sym]
            # Anti-Trap: 用开盘 1H bar 判 gap (open vs 前 1H close)
            pre = sym_df[sym_df['ts'] < open_utc]
            if pre.empty:
                continue
            prev_close = float(pre['close'].iloc[-1])
            bar0 = sym_df[sym_df['ts'] >= open_utc]
            if bar0.empty:
                continue
            open0 = float(bar0['open'].iloc[0])
            gap = (open0 / prev_close - 1) if prev_close > 0 else 0.0

            if gap >= GAP_ABANDON:
                fills.append({'symbol': sym, 'action': 'abandon', 'gap': gap})
                continue
            if gap > GAP_DIRECT:
                # 15M 确认在 1H 粒度上近似: 第 1 根 1H 收阳且收在 VWAP 上方 → 用 close>open 且 close>均价近似
                b0 = bar0.iloc[0]
                approx_vwap = (b0['high'] + b0['low'] + b0['close']) / 3.0
                if not (b0['close'] > b0['open'] and b0['close'] > approx_vwap):
                    fills.append({'symbol': sym, 'action': 'wait_15m_reject', 'gap': gap})
                    continue
                # 通过 → 从第 2 根 1H bar 入场 (13:45 后)
                entry_ts = bar0['ts'].iloc[1] if len(bar0) > 1 else None
                if entry_ts is None:
                    continue
                sim = simulate_position(sym_df, entry_ts, w, TRAIL_PCT, HARD_STOP_PCT, MAX_HOLD_DAYS)
            else:
                entry_ts = bar0['ts'].iloc[0]
                sim = simulate_position(sym_df, entry_ts, w, TRAIL_PCT, HARD_STOP_PCT, MAX_HOLD_DAYS)

            if sim:
                day_pnl += sim['ret']
                fills.append({'symbol': sym, 'action': 'filled', 'gap': gap,
                              'reason': sim['reason'], 'ret': sim['ret'],
                              'bars': sim['bars'], 'w': w})
        if fills:
            daily_records.append({'date': d, 'pnl': day_pnl, 'fills': fills})
        d += timedelta(days=1)

    # ===== 统计 =====
    if not daily_records:
        print("\nNo signals generated.")
        return

    rets = pd.DataFrame([{'date': r['date'], 'ret': r['pnl']} for r in daily_records])
    rets['cum'] = (1 + rets['ret']).cumprod() - 1
    total = float(rets['cum'].iloc[-1])
    n_days = len(rets)
    n_positions = sum(len([f for f in r['fills'] if f['action'] == 'filled']) for r in daily_records)
    n_abandon = sum(len([f for f in r['fills'] if f['action'] == 'abandon']) for r in daily_records)
    n_reject = sum(len([f for f in r['fills'] if f['action'] == 'wait_15m_reject']) for r in daily_records)
    reasons = {}
    for r in daily_records:
        for f in r['fills']:
            if f['action'] == 'filled':
                reasons[f['reason']] = reasons.get(f['reason'], 0) + 1
    cum = rets['cum']
    peak = cum.cummax()
    mdd = float(((cum - peak) / peak).min())
    std = float(rets['ret'].std())
    # P# 修复 (2026-08-22 回炉): 年化分母改用信号首末日期自然日跨度 (原用有成交信号日数, 空仓日不计导致夸大)
    days_span = (rets['date'].iloc[-1] - rets['date'].iloc[0]).days + 1
    ann = ((1 + total) ** (252 / days_span) - 1) if (total > -1 and days_span > 0) else float('nan')
    per_pos = [f['ret'] for r in daily_records for f in r['fills'] if f['action'] == 'filled']
    # 账本口径回撤: 等权日收益序列 (日 PnL 为全组合口径, 不叠加上日盈亏)
    daily_pnl = pd.Series([r['pnl'] for r in daily_records])
    equity = (1 + daily_pnl).cumprod()
    eq_mdd = float(((equity - equity.cummax()) / equity.cummax()).min())

    print(f"\n  Period:      {rets['date'].iloc[0]} ~ {rets['date'].iloc[-1]}  ({n_days} 个信号日)")
    print(f"  Positions:   {n_positions} 笔 (放弃 {n_abandon} | 15M拒绝 {n_reject})")
    print(f"  Total:       {total:+.2%}   Annualized: {ann:+.1%}")
    print(f"  Per-trade:   mean {np.mean(per_pos):+.2%}  win {(np.array(per_pos) > 0).mean():.1%}  "
          f"(n={len(per_pos)})")
    print(f"  Sharpe(daily~): {rets['ret'].mean() / std * np.sqrt(252):.2f}  MDD(账本口径): {eq_mdd:.1%}")
    print(f"  Exits:       " + " | ".join(f"{k}={v}" for k, v in sorted(reasons.items())))

    print(f"\n  {'日期':<12} {'PnL':>8}  明细")
    for r in daily_records[-14:]:
        det = ", ".join(f"{f['symbol']}({f.get('reason', f['action'])[:9]},{f.get('ret', 0):+.1%})"
                        for f in r['fills'])
        print(f"  {str(r['date']):<12} {r['pnl']:>+7.2%}  {det}")

    verdict = "样本充足" if n_positions >= 30 else "样本不足 (<30 笔) — 仅方向参考"
    print(f"\n  Verdict: {verdict}")


if __name__ == '__main__':
    import io
    import contextlib
    print("### 修正参数 (trail 5%) ###")
    run_v30_backtest()
    print("\n\n### 设计图原参数 (trail 3.5%) 对照 ###")
    TRAIL_PCT = 0.035
    run_v30_backtest()
