#!/usr/bin/env python3
"""Parse verbose backtest output for deep analysis."""
import subprocess
import re
from collections import Counter, defaultdict

result = subprocess.run(
    ['python', 'backtest_cli.py', '--start', '2025-06-01', '--end', '2026-07-31', '--mode', 'compound', '--verbose'],
    capture_output=True, text=True, cwd=r'D:\XNLH\quant'
)

lines = result.stdout.strip().split('\n')

# Parse trade lines: "     1  HYPE   LONG  2026-07-01 06:00:00+00:00   65.2135  2026-07-01 12:00:00+00:00   62.6309    -4.06%    -1.62%  trailing_sl"
trades = []
trade_pattern = re.compile(
    r'\s*(\d+)\s+(BTC|HYPE|ZEC)\s+(LONG|SHORT)\s+(\S+)\s+([\d.]+)\s+(\S+)\s+([\d.]+)\s+([+-]?[\d.]+)%\s+([+-]?[\d.]+)%\s+(\w+)'
)

for line in lines:
    m = trade_pattern.search(line)
    if m:
        trades.append({
            'idx': int(m.group(1)),
            'symbol': m.group(2),
            'direction': m.group(3),
            'entry_time': m.group(4),
            'entry_price': float(m.group(5)),
            'exit_time': m.group(6),
            'exit_price': float(m.group(7)),
            'pnl_pct': float(m.group(8)),
            'pnl_weighted': float(m.group(9)),
            'exit_type': m.group(10),
        })

print(f"=== TOTAL TRADES PARSED: {len(trades)} ===\n")

if not trades:
    print("No trades parsed.")
    # Debug: print some lines
    for line in lines[10:15]:
        print(f"  DEBUG: [{line}]")
    exit()

# 1. Exit type distribution
print("=== EXIT TYPE DISTRIBUTION ===")
exit_types = Counter(t['exit_type'] for t in trades)
for et, count in exit_types.most_common():
    pct = count / len(trades) * 100
    pnls = [t['pnl_pct'] for t in trades if t['exit_type'] == et]
    avg_pnl = sum(pnls) / len(pnls) if pnls else 0
    wins = sum(1 for p in pnls if p > 0)
    print(f"  {et:25s}: {count:4d} ({pct:5.1f}%)  avg_pnl={avg_pnl:+.2f}%  WR={wins}/{count} ({wins/count*100:.0f}%)")

# 2. Win/Loss streaks
print("\n=== WIN/LOSS STREAKS ===")
max_win_streak = 0
max_loss_streak = 0
cur_win = 0
cur_loss = 0
for t in trades:
    if t['pnl_pct'] > 0:
        cur_win += 1
        cur_loss = 0
        max_win_streak = max(max_win_streak, cur_win)
    else:
        cur_loss += 1
        cur_win = 0
        max_loss_streak = max(max_loss_streak, cur_loss)
print(f"  Max consecutive wins:   {max_win_streak}")
print(f"  Max consecutive losses: {max_loss_streak}")

# 3. Monthly breakdown
print("\n=== MONTHLY BREAKDOWN ===")
monthly = defaultdict(lambda: {'trades': 0, 'wins': 0, 'pnl_pct_sum': 0})
for t in trades:
    ts = t['exit_time']
    month = ts[:7] if len(ts) >= 7 else 'unknown'
    monthly[month]['trades'] += 1
    monthly[month]['pnl_pct_sum'] += t['pnl_pct']
    if t['pnl_pct'] > 0:
        monthly[month]['wins'] += 1
for month in sorted(monthly.keys()):
    m = monthly[month]
    wr = m['wins'] / m['trades'] * 100 if m['trades'] > 0 else 0
    print(f"  {month}: {m['trades']:3d} trades, WR={wr:5.1f}%, sum_pnl_pct={m['pnl_pct_sum']:+8.2f}%")

# 4. Per-symbol analysis
print("\n=== PER-SYMBOL ANALYSIS ===")
by_symbol = defaultdict(lambda: {'trades': 0, 'wins': 0, 'pnl_pct_sum': 0, 'tp': 0, 'sl': 0, 'trail': 0, 'signal': 0, 'reversal': 0, 'timeout': 0, 'force': 0})
for t in trades:
    sym = t['symbol']
    by_symbol[sym]['trades'] += 1
    by_symbol[sym]['pnl_pct_sum'] += t['pnl_pct']
    if t['pnl_pct'] > 0:
        by_symbol[sym]['wins'] += 1
    et = t['exit_type']
    if 'take_profit' in et:
        by_symbol[sym]['tp'] += 1
    elif 'trailing' in et or 'trail' in et:
        by_symbol[sym]['trail'] += 1
    elif 'signal' in et and 'reversal' not in et:
        by_symbol[sym]['signal'] += 1
    elif 'reversal' in et:
        by_symbol[sym]['reversal'] += 1
    elif 'force' in et:
        by_symbol[sym]['force'] += 1
    elif 'timeout' in et:
        by_symbol[sym]['timeout'] += 1
for sym in sorted(by_symbol.keys()):
    s = by_symbol[sym]
    wr = s['wins'] / s['trades'] * 100 if s['trades'] > 0 else 0
    print(f"  {sym}: {s['trades']:3d} trades, WR={wr:5.1f}%, sum_pnl_pct={s['pnl_pct_sum']:+8.2f}%")
    print(f"       TP={s['tp']} Trail={s['trail']} Signal={s['signal']} Reversal={s['reversal']} Timeout={s['timeout']} Force={s['force']}")

# 5. Profit factor
print("\n=== PROFIT METRICS ===")
wins_list = [t['pnl_pct'] for t in trades if t['pnl_pct'] > 0]
losses_list = [t['pnl_pct'] for t in trades if t['pnl_pct'] <= 0]
gross_profit = sum(wins_list)
gross_loss = abs(sum(losses_list))
pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')
print(f"  Total trades:     {len(trades)}")
print(f"  Wins:             {len(wins_list)} ({len(wins_list)/len(trades)*100:.1f}%)")
print(f"  Losses:           {len(losses_list)} ({len(losses_list)/len(trades)*100:.1f}%)")
print(f"  Gross profit:     {gross_profit:+.2f}%")
print(f"  Gross loss:       {-gross_loss:+.2f}%")
print(f"  Profit factor:    {pf:.2f}")
print(f"  Avg win:          {sum(wins_list)/len(wins_list):+.2f}%")
print(f"  Avg loss:         {sum(losses_list)/len(losses_list):+.2f}%")
print(f"  Payoff ratio:     {abs(sum(wins_list)/len(wins_list)) / abs(sum(losses_list)/len(losses_list)):.2f}")

# 6. July 2026 detail (worst month)
print("\n=== JULY 2026 DETAIL (worst month) ===")
july_trades = [t for t in trades if '2026-07' in t['exit_time']]
july_wins = [t for t in july_trades if t['pnl_pct'] > 0]
july_losses = [t for t in july_trades if t['pnl_pct'] <= 0]
print(f"  Trades: {len(july_trades)}, Wins: {len(july_wins)}, Losses: {len(july_losses)}")
print(f"  WR: {len(july_wins)/len(july_trades)*100:.1f}%")
if july_wins:
    print(f"  Avg win:  {sum(t['pnl_pct'] for t in july_wins)/len(july_wins):+.2f}%")
if july_losses:
    print(f"  Avg loss: {sum(t['pnl_pct'] for t in july_losses)/len(july_losses):+.2f}%")
print(f"  Worst trade: {min(t['pnl_pct'] for t in july_trades):+.2f}%")
print(f"  Best trade:  {max(t['pnl_pct'] for t in july_trades):+.2f}%")
# Exit type breakdown for July
july_exits = Counter(t['exit_type'] for t in july_trades)
print(f"  Exit types: {dict(july_exits)}")
# Consecutive losses
max_july_loss_streak = 0
cur = 0
for t in july_trades:
    if t['pnl_pct'] <= 0:
        cur += 1
        max_july_loss_streak = max(max_july_loss_streak, cur)
    else:
        cur = 0
print(f"  Max consecutive losses: {max_july_loss_streak}")

# 7. Direction analysis
print("\n=== LONG vs SHORT ===")
longs = [t for t in trades if t['direction'] == 'LONG']
shorts = [t for t in trades if t['direction'] == 'SHORT']
long_wins = sum(1 for t in longs if t['pnl_pct'] > 0)
short_wins = sum(1 for t in shorts if t['pnl_pct'] > 0)
print(f"  LONG:  {len(longs):3d} trades, WR={long_wins/len(longs)*100:.1f}%, sum_pnl={sum(t['pnl_pct'] for t in longs):+.2f}%")
print(f"  SHORT: {len(shorts):3d} trades, WR={short_wins/len(shorts)*100:.1f}%, sum_pnl={sum(t['pnl_pct'] for t in shorts):+.2f}%")
