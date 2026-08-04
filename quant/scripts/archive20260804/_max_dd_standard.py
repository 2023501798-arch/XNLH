#!/usr/bin/env python3
"""Max drawdown using EXACT standard backtest_cli.py compounding logic."""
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
START = '2025-06-01'
END = '2026-07-31'

# === Exact same data loading as backtest_cli.py ===
db_conn = sqlite3.connect(DB)
ohlcv_raw = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE symbol IN ('BTC','HYPE','ZEC')", db_conn)
oi_raw = pd.read_sql(f"SELECT * FROM open_interest WHERE symbol IN ('BTC','HYPE','ZEC')", db_conn)
db_conn.close()

# === Exact same engine setup as backtest_cli.py ===
engine = SLTPEngine(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee=0.0005, slippage=0.0001, pos_size=0.40, leverage=1.0, max_hold=4,
)

# === Exact same signal generation + engine.run as backtest_cli.py ===
all_trades = []
for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is None:
        continue
    _, trades, _ = engine.run(d6, d6['signal'])
    for t in trades:
        t['symbol'] = sym
        t['entry_time'] = str(d6.index[t['entry_idx']])
        t['exit_time']  = str(d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else d6.index[-1])
    all_trades.extend(trades)

# === Exact same filtering as backtest_cli.py ===
all_trades.sort(key=lambda x: x['exit_time'])
in_range = [t for t in all_trades if START <= t['entry_time'][:10] <= END]

print(f"Trades in range: {len(in_range)}")

# === Exact same compounding as backtest_cli.py line 206-231 ===
bal = INITIAL_CAPITAL
equity_curve = []

for t in in_range:
    w   = WEIGHTS.get(t['symbol'], 1 / len(SYMBOLS))
    pnl = bal * w * t['net_return']
    bal += pnl
    
    equity_curve.append({
        'exit_time': t['exit_time'],
        'equity': bal,
        'pnl': pnl,
        'symbol': t['symbol'],
        'net_return': t['net_return'],
        'weight': w,
        'exit_type': t['exit_type'],
    })

final_bal = bal
total_ret = (final_bal / INITIAL_CAPITAL - 1) * 100

print(f"\nStart=${INITIAL_CAPITAL:.2f}  End=${final_bal:.2f}  TotalReturn={total_ret:+.2f}%")
print(f"(Standard CLI reports: Start=$547.00  End=$159225.89  TotalReturn=+29008.94%)")

# === Now calculate max drawdown from this equity curve ===
peak = INITIAL_CAPITAL
max_dd_pct = 0
max_dd_abs = 0
max_dd_peak_eq = 0
max_dd_trough_eq = 0
max_dd_peak_date = ''
max_dd_trough_date = ''
cur_peak = INITIAL_CAPITAL
cur_peak_date = ''

for point in equity_curve:
    if point['equity'] > cur_peak:
        cur_peak = point['equity']
        cur_peak_date = point['exit_time']
    
    dd_abs = cur_peak - point['equity']
    dd_pct = dd_abs / cur_peak if cur_peak > 0 else 0
    
    if dd_pct > max_dd_pct:
        max_dd_pct = dd_pct
        max_dd_abs = dd_abs
        max_dd_peak_eq = cur_peak
        max_dd_trough_eq = point['equity']
        max_dd_peak_date = cur_peak_date
        max_dd_trough_date = point['exit_time']

print(f"\n=== MAX DRAWDOWN (Standard CLI compounding) ===")
print(f"  Peak:    ${max_dd_peak_eq:>12,.2f}  ({max_dd_peak_date})")
print(f"  Trough:  ${max_dd_trough_eq:>12,.2f}  ({max_dd_trough_date})")
print(f"  DD (abs): ${max_dd_abs:>11,.2f}")
print(f"  DD (pct): {max_dd_pct:.2%}")

# Top 5 drawdowns
print(f"\n=== TOP 5 DRAWDOWNS ===")
dd_periods = []
cur_peak = INITIAL_CAPITAL
cur_peak_date = ''
in_dd = False
dd_start = ''
dd_max = 0
dd_max_date = ''
dd_peak_eq = 0

for point in equity_curve:
    if point['equity'] > cur_peak:
        if in_dd and dd_max > 0.001:
            dd_periods.append({
                'peak_date': dd_start,
                'trough_date': dd_max_date,
                'peak_eq': dd_peak_eq,
                'trough_eq': dd_peak_eq * (1 - dd_max),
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
            dd_peak_eq = cur_peak
            dd_max = 0
        dd = (cur_peak - point['equity']) / cur_peak if cur_peak > 0 else 0
        if dd > dd_max:
            dd_max = dd
            dd_max_date = point['exit_time']

dd_periods.sort(key=lambda x: x['dd_pct'], reverse=True)
for i, dp in enumerate(dd_periods[:5]):
    print(f"  #{i+1}: {dp['dd_pct']:.2%}  {dp['peak_date']} ${dp['peak_eq']:,.0f} -> {dp['trough_date']} ${dp['trough_eq']:,.0f}")

# Monthly
print(f"\n=== MONTHLY DRAWDOWN ===")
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
    print(f"  {month}: max_dd={month_max_dd:.2%}  start=${points[0]['equity']:>10,.0f}  end=${points[-1]['equity']:>10,.0f}")
