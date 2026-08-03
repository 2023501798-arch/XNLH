#!/usr/bin/env python3
"""Run backtest with OLD DB (Aug 2, before INSERT OR REPLACE fix)."""
import sys
sys.path.insert(0, r'D:\XNLH\quant')

import pandas as pd
import sqlite3
from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

DB_OLD = r'D:\XNLH\data\alpha_os.db'  # Aug 2, before fix
SYMBOLS = ['BTC', 'HYPE', 'ZEC']
WEIGHTS = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}
INITIAL_CAPITAL = 547.0

engine = SLTPEngine(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee=0.0005, slippage=0.0001, pos_size=0.40, leverage=1.0, max_hold=4,
)

warmup_start = (pd.Timestamp('2025-06-01') - pd.Timedelta(days=30)).strftime('%Y-%m-%d')
end_str = (pd.Timestamp('2026-07-31') + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
conn = sqlite3.connect(DB_OLD)
sym_filter = ' OR '.join(f"symbol LIKE '%{s}%'" for s in SYMBOLS)
ohlcv_raw = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE ts >= '{warmup_start}' AND ts < '{end_str}' AND ({sym_filter})", conn)
oi_raw = pd.read_sql(f"SELECT * FROM open_interest WHERE ts >= '{warmup_start}' AND ts < '{end_str}' AND ({sym_filter})", conn)
conn.close()

print(f"Data loaded from OLD DB: {len(ohlcv_raw)} OHLCV rows, {len(oi_raw)} OI rows")

all_trades = []
for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is None:
        continue
    _, trades, _ = engine.run(d6, d6['signal'])
    for t in trades:
        t['symbol'] = sym
        ei = min(t['entry_idx'], len(d6)-1)
        xi = min(t['exit_idx'], len(d6)-1)
        t['entry_time'] = str(d6.index[ei])
        t['exit_time'] = str(d6.index[xi])
    all_trades.extend(trades)
    print(f"  {sym}: {len(trades)} total trades")

all_trades.sort(key=lambda x: x['exit_time'])
in_range = [t for t in all_trades if '2025-06-01' <= t['entry_time'][:10] <= '2026-07-31']
print(f"\nTrades in range: {len(in_range)}")

bal = INITIAL_CAPITAL
monthly = {}
wins = losses = 0
for t in in_range:
    w = WEIGHTS.get(t['symbol'], 1 / len(SYMBOLS))
    pnl = bal * w * t['net_return']
    bal += pnl
    m = t['exit_time'][:7]
    if m not in monthly:
        monthly[m] = {'start': bal - pnl, 'end': bal, 'pnl': 0.0, 'trades': 0, 'wins': 0}
    monthly[m]['end'] = bal
    monthly[m]['pnl'] += pnl
    monthly[m]['trades'] += 1
    if t['net_return'] > 0:
        monthly[m]['wins'] += 1
        wins += 1
    else:
        losses += 1

print("\n" + "=" * 74)
print("  OLD DB + NEW ENGINE COMPOUNDING RETURNS")
print("=" * 74)
print(f"  {'Month':<10} {'Start':>10} {'End':>10} {'PnL':>10} {'Ret':>8} {'Trades':>7} {'WR':>6}")
print("  " + "-" * 72)
for m, d in sorted(monthly.items()):
    ret = (d['end'] / d['start'] - 1) * 100
    wr = d['wins'] / d['trades'] * 100 if d['trades'] else 0
    print(f"  {m:<10} ${d['start']:>9.2f} ${d['end']:>9.2f} ${d['pnl']:>+9.2f}  {ret:>+7.2f}%  {d['trades']:>6}  {wr:>5.1f}%")
print("=" * 74)

total_ret = (bal / INITIAL_CAPITAL - 1) * 100
wr_total = wins / len(in_range) * 100
print(f"\n  Start=${INITIAL_CAPITAL:.2f}  End=${bal:.2f}  TotalReturn={total_ret:+.2f}%  WR={wr_total:.1f}%  (W={wins} L={losses})")

print(f"\n  Comparison:")
print(f"    OLD DB + NEW engine: ${bal:,.2f}  ({total_ret:+.2f}%)")
print(f"    NEW DB + NEW engine: $159,225.89  (+29008.94%)")
print(f"    OLD DB + OLD engine: $353,169.87  (+64464.88%)")

# Max drawdown
print("\n=== MAX DRAWDOWN ===")
bal2 = INITIAL_CAPITAL
eq_curve = []
for t in in_range:
    w = WEIGHTS.get(t['symbol'], 1 / len(SYMBOLS))
    pnl = bal2 * w * t['net_return']
    bal2 += pnl
    eq_curve.append({'exit_time': t['exit_time'], 'equity': bal2})

cur_peak = INITIAL_CAPITAL
max_dd = 0
max_dd_peak = 0
max_dd_trough = 0
max_dd_peak_date = ''
max_dd_trough_date = ''
for p in eq_curve:
    if p['equity'] > cur_peak:
        cur_peak = p['equity']
    dd = (cur_peak - p['equity']) / cur_peak if cur_peak > 0 else 0
    if dd > max_dd:
        max_dd = dd
        max_dd_peak = cur_peak
        max_dd_trough = p['equity']
        max_dd_peak_date = p['exit_time'] if p['equity'] == cur_peak else max_dd_peak_date
        max_dd_trough_date = p['exit_time']

print(f"  Peak:   ${max_dd_peak:>12,.2f}")
print(f"  Trough: ${max_dd_trough:>12,.2f}")
print(f"  DD:     {max_dd*100:.2f}%")
