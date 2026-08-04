#!/usr/bin/env python3
"""Calculate max drawdown from compounding backtest."""
import sys
sys.path.insert(0, r'D:\XNLH\quant')

import pandas as pd
import sqlite3
from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

DB = r"D:\XNLH\quant\data\alpha_os.db"
SYMBOLS = ['BTC', 'HYPE', 'ZEC']
WEIGHTS = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}
INITIAL_CAPITAL = 547.0

db_conn = sqlite3.connect(DB)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol IN ('BTC','HYPE','ZEC') AND ts >= '2025-06-01' AND ts <= '2026-07-31'", db_conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest WHERE symbol IN ('BTC','HYPE','ZEC') AND ts >= '2025-06-01' AND ts <= '2026-07-31'", db_conn)
db_conn.close()

engine = SLTPEngine(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee=0.0005, slippage=0.0001, pos_size=0.40, leverage=1.0, max_hold=4,
)

all_trades = []
for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is None:
        continue
    _, trades, _ = engine.run(d6, d6['signal'])
    for t in trades:
        t['symbol'] = sym
        t['entry_time_str'] = str(d6.index[t['entry_idx']])
        t['exit_time_str'] = str(d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else d6.index[-1])
        t['pnl_pct'] = t.get('net_return', 0)
    all_trades.extend(trades)

all_trades.sort(key=lambda x: x['exit_time_str'])

# Simulate compounding equity curve
equity = INITIAL_CAPITAL
peak = equity
max_dd_abs = 0
max_dd_pct = 0
max_dd_peak = 0
max_dd_trough = 0
max_dd_peak_date = ''
max_dd_trough_date = ''

# Track equity at each trade
equity_curve = []
for t in all_trades:
    # Each trade's capital return = pnl_pct * weight * current_equity
    weight = WEIGHTS.get(t['symbol'], 0.33)
    cap_return = t['pnl_pct'] * weight
    pnl_usd = equity * cap_return
    equity += pnl_usd
    
    if equity > peak:
        peak = equity
    
    dd_abs = peak - equity
    dd_pct = dd_abs / peak if peak > 0 else 0
    
    equity_curve.append({
        'exit_time': t['exit_time_str'],
        'equity': equity,
        'peak': peak,
        'dd_pct': dd_pct,
        'pnl_usd': pnl_usd,
        'symbol': t['symbol'],
        'pnl_pct': t['pnl_pct'],
    })
    
    if dd_pct > max_dd_pct:
        max_dd_pct = dd_pct
        max_dd_abs = dd_abs
        max_dd_peak = peak
        max_dd_trough = equity
        max_dd_peak_date = equity_curve[-1]['exit_time']  # will refine
        max_dd_trough_date = t['exit_time_str']

# Find the actual peak date before the max drawdown
# Walk through equity curve to find peak date
peak_val = INITIAL_CAPITAL
peak_date = ''
trough_date = ''
cur_peak = INITIAL_CAPITAL
cur_peak_date = ''
for i, point in enumerate(equity_curve):
    if point['equity'] > cur_peak:
        cur_peak = point['equity']
        cur_peak_date = point['exit_time']
    if point['dd_pct'] >= max_dd_pct - 0.0001:  # found the max dd point
        peak_date = cur_peak_date
        trough_date = point['exit_time']
        break

print("=== MAX DRAWDOWN (Compounding) ===")
print(f"  Peak equity:     ${max_dd_peak:,.2f}  ({peak_date})")
print(f"  Trough equity:   ${max_dd_trough:,.2f}  ({trough_date})")
print(f"  Max DD (abs):    ${max_dd_abs:,.2f}")
print(f"  Max DD (pct):    {max_dd_pct:.2%}")
print(f"  Initial capital: ${INITIAL_CAPITAL:.2f}")
print(f"  Final equity:    ${equity:,.2f}")
print(f"  Total return:    {(equity/INITIAL_CAPITAL - 1)*100:.2f}%")

# Top 5 drawdowns
print("\n=== TOP 5 DRAWDOWNS ===")
# Find all drawdown periods
dd_periods = []
cur_peak = INITIAL_CAPITAL
cur_peak_date = ''
in_dd = False
dd_start = ''
dd_max = 0
dd_max_date = ''
for point in equity_curve:
    if point['equity'] > cur_peak:
        if in_dd and dd_max > 0.01:
            dd_periods.append({
                'peak_date': dd_start,
                'trough_date': dd_max_date,
                'peak_equity': cur_peak,
                'trough_equity': cur_peak * (1 - dd_max),
                'dd_pct': dd_max,
            })
        cur_peak = point['equity']
        cur_peak_date = point['exit_time']
        in_dd = False
        dd_max = 0
    else:
        if not in_dd:
            in_dd = True
            dd_start = cur_peak_date
            dd_max = 0
        dd = (cur_peak - point['equity']) / cur_peak if cur_peak > 0 else 0
        if dd > dd_max:
            dd_max = dd
            dd_max_date = point['exit_time']

# Sort by dd_pct descending
dd_periods.sort(key=lambda x: x['dd_pct'], reverse=True)
for i, dp in enumerate(dd_periods[:5]):
    print(f"  #{i+1}: {dp['dd_pct']:.2%}  peak={dp['peak_date']} ${dp['peak_equity']:,.0f} -> trough={dp['trough_date']} ${dp['trough_equity']:,.0f}")

# Monthly max DD
print("\n=== MONTHLY MAX DD ===")
from collections import defaultdict
monthly_eq = defaultdict(list)
for point in equity_curve:
    month = point['exit_time'][:7]
    monthly_eq[month].append(point)

for month in sorted(monthly_eq.keys()):
    points = monthly_eq[month]
    month_peak = points[0]['equity']
    month_max_dd = 0
    for p in points:
        if p['equity'] > month_peak:
            month_peak = p['equity']
        dd = (month_peak - p['equity']) / month_peak if month_peak > 0 else 0
        if dd > month_max_dd:
            month_max_dd = dd
    print(f"  {month}: max_dd={month_max_dd:.2%}  start_eq=${points[0]['equity']:,.0f}  end_eq=${points[-1]['equity']:,.0f}")
