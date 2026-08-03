#!/usr/bin/env python3
"""Max drawdown for 2026-01-01 to 2026-07-31."""
import re

WEIGHTS = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}
INITIAL_CAPITAL = 547.0

trades = []
with open(r'D:\XNLH\quant\scripts\_trades_2026.txt', 'r', encoding='utf-8') as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        parts = re.split(r'\s+', line)
        if len(parts) < 10:
            continue
        try:
            idx = int(parts[0])
        except ValueError:
            continue
        symbol = parts[1]
        exit_time = parts[6] + ' ' + parts[7]
        
        net_pct_str = None
        for p in parts[9:]:
            if p.endswith('%'):
                net_pct_str = p
                break
        if net_pct_str is None:
            continue
        net_return = float(net_pct_str.replace('%', '').replace('+', '')) / 100
        trades.append({
            'symbol': symbol,
            'exit_time': exit_time,
            'net_return': net_return,
        })

trades.sort(key=lambda x: x['exit_time'])
print(f"Total trades: {len(trades)}")

bal = INITIAL_CAPITAL
equity_curve = []
for t in trades:
    w = WEIGHTS.get(t['symbol'], 1 / 3)
    pnl = bal * w * t['net_return']
    bal += pnl
    equity_curve.append({
        'exit_time': t['exit_time'],
        'equity': bal,
        'symbol': t['symbol'],
        'net_return': t['net_return'],
    })

final_bal = bal
print(f"Start=${INITIAL_CAPITAL:.2f}  End=${final_bal:.2f}  Return={(final_bal/INITIAL_CAPITAL-1)*100:+.2f}%")

# Max drawdown
cur_peak = INITIAL_CAPITAL
cur_peak_date = ''
max_dd_pct = 0
max_dd_peak_eq = 0
max_dd_trough_eq = 0
max_dd_peak_date = ''
max_dd_trough_date = ''

for point in equity_curve:
    if point['equity'] > cur_peak:
        cur_peak = point['equity']
        cur_peak_date = point['exit_time']
    dd_abs = cur_peak - point['equity']
    dd_pct = dd_abs / cur_peak if cur_peak > 0 else 0
    if dd_pct > max_dd_pct:
        max_dd_pct = dd_pct
        max_dd_peak_eq = cur_peak
        max_dd_trough_eq = point['equity']
        max_dd_peak_date = cur_peak_date
        max_dd_trough_date = point['exit_time']

print(f"\n=== MAX DRAWDOWN (2026-01 ~ 2026-07) ===")
print(f"  Peak:    ${max_dd_peak_eq:>12,.2f}  ({max_dd_peak_date})")
print(f"  Trough:  ${max_dd_trough_eq:>12,.2f}  ({max_dd_trough_date})")
print(f"  DD (abs): ${max_dd_peak_eq - max_dd_trough_eq:>11,.2f}")
print(f"  DD (pct): {max_dd_pct*100:.2f}%")

# Monthly
from collections import defaultdict
monthly_eq = defaultdict(list)
for point in equity_curve:
    monthly_eq[point['exit_time'][:7]].append(point)

print(f"\n=== MONTHLY ===")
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
    print(f"  {month}: max_dd={month_max_dd*100:.2f}%  start=${points[0]['equity']:>10,.0f}  end=${points[-1]['equity']:>10,.0f}")
