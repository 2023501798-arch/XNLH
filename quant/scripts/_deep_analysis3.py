#!/usr/bin/env python3
"""Direct backtest analysis - call SLTPEngine directly, analyze trades dict."""
import sys
sys.path.insert(0, r'D:\XNLH\quant')

import pandas as pd
from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal
from collections import Counter, defaultdict
from datetime import datetime

# Load data
DB = r"D:\XNLH\quant\data\alpha_os.db"
SYMBOLS = ['BTC', 'HYPE', 'ZEC']
WEIGHTS = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}

import sqlite3
db_conn = sqlite3.connect(DB)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol IN ('BTC','HYPE','ZEC') AND ts >= '2025-06-01' AND ts <= '2026-07-31'", db_conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest WHERE symbol IN ('BTC','HYPE','ZEC') AND ts >= '2025-06-01' AND ts <= '2026-07-31'", db_conn)
db_conn.close()

print(f"Data: {len(ohlcv_raw)} OHLCV, {len(oi_raw)} OI")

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
    all_trades.extend(trades)
    print(f"  {sym}: {len(trades)} trades")

all_trades.sort(key=lambda x: x['exit_time_str'])
print(f"\nTotal: {len(all_trades)} trades\n")

# Map trade dict keys: net_return = pnl_pct, direction = pos (1=LONG, -1=SHORT)
for t in all_trades:
    t['pnl_pct'] = t.get('net_return', t.get('return', 0))
    t['pos'] = t.get('direction', 0)

# 1. Exit type distribution
print("=== EXIT TYPE DISTRIBUTION ===")
exit_types = Counter(t['exit_type'] for t in all_trades)
for et, count in exit_types.most_common():
    pct = count / len(all_trades) * 100
    pnls = [t['pnl_pct'] for t in all_trades if t['exit_type'] == et]
    avg_pnl = sum(pnls) / len(pnls) if pnls else 0
    wins = sum(1 for p in pnls if p > 0)
    print(f"  {et:25s}: {count:4d} ({pct:5.1f}%)  avg_pnl={avg_pnl:+.2f}%  WR={wins}/{count} ({wins/count*100:.0f}%)")

# 2. Win/Loss streaks
print("\n=== WIN/LOSS STREAKS ===")
max_win_streak = 0
max_loss_streak = 0
cur_win = 0
cur_loss = 0
for t in all_trades:
    if t['pnl_pct'] > 0:
        cur_win += 1; cur_loss = 0
        max_win_streak = max(max_win_streak, cur_win)
    else:
        cur_loss += 1; cur_win = 0
        max_loss_streak = max(max_loss_streak, cur_loss)
print(f"  Max consecutive wins:   {max_win_streak}")
print(f"  Max consecutive losses: {max_loss_streak}")

# 3. Monthly breakdown
print("\n=== MONTHLY BREAKDOWN ===")
monthly = defaultdict(lambda: {'trades': 0, 'wins': 0, 'pnl_pct_sum': 0})
for t in all_trades:
    month = t['exit_time_str'][:7]
    monthly[month]['trades'] += 1
    monthly[month]['pnl_pct_sum'] += t['pnl_pct']
    if t['pnl_pct'] > 0:
        monthly[month]['wins'] += 1
for month in sorted(monthly.keys()):
    m = monthly[month]
    wr = m['wins'] / m['trades'] * 100 if m['trades'] > 0 else 0
    print(f"  {month}: {m['trades']:3d} trades, WR={wr:5.1f}%, sum_pnl_pct={m['pnl_pct_sum']:+8.2f}%")

# 4. Per-symbol
print("\n=== PER-SYMBOL ANALYSIS ===")
by_sym = defaultdict(lambda: {'trades': 0, 'wins': 0, 'pnl_sum': 0})
for t in all_trades:
    s = by_sym[t['symbol']]
    s['trades'] += 1; s['pnl_sum'] += t['pnl_pct']
    if t['pnl_pct'] > 0: s['wins'] += 1
for sym in SYMBOLS:
    s = by_sym[sym]
    wr = s['wins'] / s['trades'] * 100 if s['trades'] > 0 else 0
    print(f"  {sym}: {s['trades']:3d} trades, WR={wr:5.1f}%, sum_pnl={s['pnl_sum']:+8.2f}%")

# 5. Profit metrics
print("\n=== PROFIT METRICS ===")
wins_list = [t['pnl_pct'] for t in all_trades if t['pnl_pct'] > 0]
losses_list = [t['pnl_pct'] for t in all_trades if t['pnl_pct'] <= 0]
gp = sum(wins_list); gl = abs(sum(losses_list))
pf = gp / gl if gl > 0 else float('inf')
print(f"  Wins:       {len(wins_list)} ({len(wins_list)/len(all_trades)*100:.1f}%)")
print(f"  Losses:     {len(losses_list)} ({len(losses_list)/len(all_trades)*100:.1f}%)")
print(f"  Profit factor: {pf:.2f}")
print(f"  Avg win:    {sum(wins_list)/len(wins_list):+.2f}%")
print(f"  Avg loss:   {sum(losses_list)/len(losses_list):+.2f}%")
print(f"  Payoff ratio: {abs(sum(wins_list)/len(wins_list)) / abs(sum(losses_list)/len(losses_list)):.2f}")

# 6. LONG vs SHORT
print("\n=== LONG vs SHORT ===")
longs = [t for t in all_trades if t.get('pos', 0) == 1]
shorts = [t for t in all_trades if t.get('pos', 0) == -1]
lw = sum(1 for t in longs if t['pnl_pct'] > 0)
sw = sum(1 for t in shorts if t['pnl_pct'] > 0)
print(f"  LONG:  {len(longs):3d} trades, WR={lw/len(longs)*100 if longs else 0:.1f}%, sum_pnl={sum(t['pnl_pct'] for t in longs):+.2f}%")
print(f"  SHORT: {len(shorts):3d} trades, WR={sw/len(shorts)*100 if shorts else 0:.1f}%, sum_pnl={sum(t['pnl_pct'] for t in shorts):+.2f}%")

# 7. Hold time
print("\n=== HOLD TIME (bars, 1 bar = 6H) ===")
bars = [t.get('bars_held', 0) for t in all_trades if t.get('bars_held', 0) > 0]
if bars:
    bars.sort()
    print(f"  Avg:    {sum(bars)/len(bars):.1f} bars ({sum(bars)/len(bars)*6:.0f}h)")
    print(f"  Median: {bars[len(bars)//2]:.0f} bars ({bars[len(bars)//2]*6:.0f}h)")
    print(f"  Max:    {max(bars):.0f} bars ({max(bars)*6:.0f}h)")
    print(f"  1 bar (6H):  {sum(1 for b in bars if b == 1):3d} ({sum(1 for b in bars if b == 1)/len(bars)*100:.1f}%)")
    print(f"  2 bars (12H): {sum(1 for b in bars if b == 2):3d} ({sum(1 for b in bars if b == 2)/len(bars)*100:.1f}%)")
    print(f"  3 bars (18H): {sum(1 for b in bars if b == 3):3d} ({sum(1 for b in bars if b == 3)/len(bars)*100:.1f}%)")
    print(f"  4 bars (24H): {sum(1 for b in bars if b == 4):3d} ({sum(1 for b in bars if b == 4)/len(bars)*100:.1f}%)")

# 8. July 2026 worst month detail
print("\n=== JULY 2026 (worst month) ===")
july = [t for t in all_trades if '2026-07' in t['exit_time_str']]
jw = [t for t in july if t['pnl_pct'] > 0]
jl = [t for t in july if t['pnl_pct'] <= 0]
print(f"  Trades: {len(july)}, Wins: {len(jw)}, Losses: {len(jl)}")
print(f"  WR: {len(jw)/len(july)*100:.1f}%")
if jw: print(f"  Avg win:  {sum(t['pnl_pct'] for t in jw)/len(jw):+.2f}%")
if jl: print(f"  Avg loss: {sum(t['pnl_pct'] for t in jl)/len(jl):+.2f}%")
print(f"  Worst trade: {min(t['pnl_pct'] for t in july):+.2f}%")
print(f"  Best trade:  {max(t['pnl_pct'] for t in july):+.2f}%")
je = Counter(t['exit_type'] for t in july)
print(f"  Exit types: {dict(je)}")
# streak
streak = 0; max_streak = 0
for t in july:
    if t['pnl_pct'] <= 0:
        streak += 1; max_streak = max(max_streak, streak)
    else:
        streak = 0
print(f"  Max consecutive losses: {max_streak}")

# 9. Walk-forward: first half vs second half
print("\n=== WALK-FORWARD (first 7 months vs last 7 months) ===")
mid = len(all_trades) // 2
h1 = all_trades[:mid]; h2 = all_trades[mid:]
h1w = sum(1 for t in h1 if t['pnl_pct'] > 0)
h2w = sum(1 for t in h2 if t['pnl_pct'] > 0)
print(f"  H1: {len(h1)} trades, WR={h1w/len(h1)*100:.1f}%, sum_pnl={sum(t['pnl_pct'] for t in h1):+.2f}%")
print(f"  H2: {len(h2)} trades, WR={h2w/len(h2)*100:.1f}%, sum_pnl={sum(t['pnl_pct'] for t in h2):+.2f}%")
