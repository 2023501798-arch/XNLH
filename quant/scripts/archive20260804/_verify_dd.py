#!/usr/bin/env python3
"""Verify max drawdown from standard CLI verbose output."""
import re

WEIGHTS = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}
INITIAL_CAPITAL = 547.0

trades = []
with open(r'D:\XNLH\quant\scripts\_trades_verbose.txt', 'r', encoding='utf-8') as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        # Format: "1  BTC    LONG  2025-06-01 18:00:00+00:00 103909.9900  2025-06-02 00:00:00+00:00 104644.4345    +0.61%    +0.24%  signal_exit"
        parts = re.split(r'\s+', line)
        if len(parts) < 10:
            continue
        try:
            idx = int(parts[0])
        except ValueError:
            continue
        
        symbol = parts[1]
        # direction = parts[2]
        # entry_time = parts[3] + ' ' + parts[4]
        # entry_price = float(parts[5])
        exit_time = parts[6] + ' ' + parts[7]
        # exit_price = float(parts[8])
        
        # Find Net% and CapRet%
        net_pct_str = None
        cap_ret_str = None
        for p in parts[9:]:
            if p.endswith('%'):
                if net_pct_str is None:
                    net_pct_str = p
                elif cap_ret_str is None:
                    cap_ret_str = p
                    break
        
        if net_pct_str is None:
            continue
        net_return = float(net_pct_str.replace('%', '').replace('+', '')) / 100
        trades.append({
            'symbol': symbol,
            'exit_time': exit_time,
            'net_return': net_return,
        })

# Sort by exit time
trades.sort(key=lambda x: x['exit_time'])

print(f"Total trades parsed: {len(trades)}")

# Exact same compounding as backtest_cli.py line 206-231
bal = INITIAL_CAPITAL
equity_curve = []

for t in trades:
    w = WEIGHTS.get(t['symbol'], 1 / 3)
    pnl = bal * w * t['net_return']
    bal += pnl
    equity_curve.append({
        'exit_time': t['exit_time'],
        'equity': bal,
        'pnl': pnl,
        'symbol': t['symbol'],
        'net_return': t['net_return'],
    })

final_bal = bal
total_ret = (final_bal / INITIAL_CAPITAL - 1) * 100
print(f"Start=${INITIAL_CAPITAL:.2f}  End=${final_bal:.2f}  TotalReturn={total_ret:+.2f}%")
print(f"(Standard CLI: Start=$547.00  End=$159,225.89  TotalReturn=+29008.94%)")

# Max drawdown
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

print(f"\n=== MAX DRAWDOWN ===")
print(f"  Peak:    ${max_dd_peak_eq:>12,.2f}  ({max_dd_peak_date})")
print(f"  Trough:  ${max_dd_trough_eq:>12,.2f}  ({max_dd_trough_date})")
print(f"  DD (abs): ${max_dd_abs:>11,.2f}")
print(f"  DD (pct): {max_dd_pct*100:.2f}%")

# Show the drawdown period trades
print(f"\n=== DRAWDOWN PERIOD TRADES (peak to trough) ===")
in_dd = False
for point in equity_curve:
    if point['exit_time'] == max_dd_peak_date:
        in_dd = True
    if in_dd:
        dd_from_peak = (max_dd_peak_eq - point['equity']) / max_dd_peak_eq * 100
        print(f"  {point['exit_time']}  {point['symbol']:>5}  net={point['net_return']*100:>+7.2f}%  "
              f"eq=${point['equity']:>12,.2f}  DD={dd_from_peak:>6.2f}%")
    if point['exit_time'] == max_dd_trough_date:
        break

# Also show top 5 drawdowns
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

# Don't forget the last one
if in_dd and dd_max > 0.001:
    dd_periods.append({
        'peak_date': dd_start,
        'trough_date': dd_max_date,
        'peak_eq': dd_peak_eq,
        'trough_eq': dd_peak_eq * (1 - dd_max),
        'dd_pct': dd_max,
    })

dd_periods.sort(key=lambda x: x['dd_pct'], reverse=True)
for i, dp in enumerate(dd_periods[:5]):
    print(f"  #{i+1}: {dp['dd_pct']*100:.2f}%  {dp['peak_date']} -> {dp['trough_date']}  "
          f"${dp['peak_eq']:,.0f} -> ${dp['trough_eq']:,.0f}")
