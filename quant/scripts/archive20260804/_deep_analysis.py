#!/usr/bin/env python3
"""Deep analysis of backtest results - exit type, monthly, drawdown, streaks."""
import sqlite3
import json
from collections import Counter, defaultdict

DB = r"D:\XNLH\quant\data\alpha_os.db"
TRADING_DB = r"D:\XNLH\quant\data\trading_log.db"

# Run backtest and analyze
import subprocess
result = subprocess.run(
    ['python', 'backtest_cli.py', '--start', '2025-06-01', '--end', '2026-07-31', '--mode', 'compound', '--json'],
    capture_output=True, text=True, cwd=r'D:\XNLH\quant'
)

# Try to parse JSON output
try:
    data = json.loads(result.stdout)
    trades = data.get('trades', [])
except:
    # Fallback: run backtest with verbose and parse
    result2 = subprocess.run(
        ['python', 'backtest_cli.py', '--start', '2025-06-01', '--end', '2026-07-31', '--mode', 'compound', '--verbose'],
        capture_output=True, text=True, cwd=r'D:\XNLH\quant'
    )
    print("=== RAW OUTPUT (last 300 lines) ===")
    lines = result2.stdout.strip().split('\n')
    for line in lines[-300:]:
        print(line)
    trades = []

if trades:
    print(f"\n=== TOTAL TRADES: {len(trades)} ===\n")

    # 1. Exit type distribution
    print("=== EXIT TYPE DISTRIBUTION ===")
    exit_types = Counter(t.get('exit_type', 'unknown') for t in trades)
    for et, count in exit_types.most_common():
        pct = count / len(trades) * 100
        # Calculate avg PnL for this exit type
        pnls = [t.get('pnl_pct', 0) for t in trades if t.get('exit_type') == et]
        avg_pnl = sum(pnls) / len(pnls) if pnls else 0
        print(f"  {et:20s}: {count:4d} ({pct:5.1f}%)  avg_pnl={avg_pnl:+.2%}")

    # 2. Win/Loss streaks
    print("\n=== WIN/LOSS STREAKS ===")
    max_win_streak = 0
    max_loss_streak = 0
    cur_win = 0
    cur_loss = 0
    for t in trades:
        if t.get('pnl', 0) > 0:
            cur_win += 1
            cur_loss = 0
            max_win_streak = max(max_win_streak, cur_win)
        else:
            cur_loss += 1
            cur_win = 0
            max_loss_streak = max(max_loss_streak, cur_loss)
    print(f"  Max win streak:  {max_win_streak}")
    print(f"  Max loss streak: {max_loss_streak}")

    # 3. Monthly PnL breakdown
    print("\n=== MONTHLY PnL ===")
    monthly = defaultdict(lambda: {'trades': 0, 'wins': 0, 'pnl': 0})
    for t in trades:
        ts = t.get('exit_time', t.get('ts', ''))
        if ts:
            month = ts[:7]
            monthly[month]['trades'] += 1
            monthly[month]['pnl'] += t.get('pnl', 0)
            if t.get('pnl', 0) > 0:
                monthly[month]['wins'] += 1
    for month in sorted(monthly.keys()):
        m = monthly[month]
        wr = m['wins'] / m['trades'] * 100 if m['trades'] > 0 else 0
        print(f"  {month}: {m['trades']:3d} trades, WR={wr:5.1f}%, PnL={m['pnl']:+10.2f}")

    # 4. Per-symbol analysis
    print("\n=== PER-SYMBOL ANALYSIS ===")
    by_symbol = defaultdict(lambda: {'trades': 0, 'wins': 0, 'pnl': 0, 'tp': 0, 'sl': 0, 'trail': 0, 'timeout': 0})
    for t in trades:
        sym = t.get('symbol', '?')
        by_symbol[sym]['trades'] += 1
        by_symbol[sym]['pnl'] += t.get('pnl', 0)
        if t.get('pnl', 0) > 0:
            by_symbol[sym]['wins'] += 1
        et = t.get('exit_type', '')
        if et == 'take_profit':
            by_symbol[sym]['tp'] += 1
        elif et in ('fixed_sl', 'stop_loss'):
            by_symbol[sym]['sl'] += 1
        elif et == 'trailing_sl':
            by_symbol[sym]['trail'] += 1
        elif et == 'timeout':
            by_symbol[sym]['timeout'] += 1
    for sym in sorted(by_symbol.keys()):
        s = by_symbol[sym]
        wr = s['wins'] / s['trades'] * 100 if s['trades'] > 0 else 0
        print(f"  {sym}: {s['trades']:3d} trades, WR={wr:5.1f}%, PnL={s['pnl']:+10.2f}  TP={s['tp']} SL={s['sl']} Trail={s['trail']} Timeout={s['timeout']}")

    # 5. Max drawdown
    print("\n=== DRAWDOWN ANALYSIS ===")
    equity = 547.0
    peak = equity
    max_dd = 0
    max_dd_pct = 0
    dd_start = None
    for t in trades:
        equity += t.get('pnl', 0)
        if equity > peak:
            peak = equity
        dd = (peak - equity) / peak if peak > 0 else 0
        if dd > max_dd_pct:
            max_dd_pct = dd
            max_dd = peak - equity
    print(f"  Max drawdown: {max_dd:.2f} USDT ({max_dd_pct:.2%})")

    # 6. Average hold time
    print("\n=== HOLD TIME ===")
    hold_times = []
    for t in trades:
        bars = t.get('bars_held', 0)
        if bars and bars > 0:
            hold_times.append(bars * 6)  # 6H bars to hours
    if hold_times:
        avg_hold = sum(hold_times) / len(hold_times)
        median_hold = sorted(hold_times)[len(hold_times)//2]
        print(f"  Avg hold: {avg_hold:.1f}h ({avg_hold/24:.1f} days)")
        print(f"  Median hold: {median_hold:.1f}h ({median_hold/24:.1f} days)")
        print(f"  Max hold: {max(hold_times):.1f}h ({max(hold_times)/24:.1f} days)")

    # 7. Profit factor
    print("\n=== PROFIT FACTOR ===")
    gross_profit = sum(t.get('pnl', 0) for t in trades if t.get('pnl', 0) > 0)
    gross_loss = abs(sum(t.get('pnl', 0) for t in trades if t.get('pnl', 0) < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')
    print(f"  Gross profit: {gross_profit:+.2f}")
    print(f"  Gross loss:   {-gross_loss:+.2f}")
    print(f"  Profit factor: {pf:.2f}")
    print(f"  Avg win:  {gross_profit / max(1, sum(1 for t in trades if t.get('pnl', 0) > 0)):+.2f}")
    print(f"  Avg loss: {-gross_loss / max(1, sum(1 for t in trades if t.get('pnl', 0) < 0)):+.2f}")
    win_count = sum(1 for t in trades if t.get('pnl', 0) > 0)
    loss_count = sum(1 for t in trades if t.get('pnl', 0) < 0)
    print(f"  Win/Loss ratio: {win_count}:{loss_count}")
    avg_win = gross_profit / max(1, win_count)
    avg_loss = gross_loss / max(1, loss_count)
    print(f"  Payoff ratio (avg_win/avg_loss): {avg_win/avg_loss:.2f}")
