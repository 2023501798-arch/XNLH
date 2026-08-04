#!/usr/bin/env python3
"""Run backtest with OLD engine (pre-87791ef) to compare July results."""
import sys
sys.path.insert(0, r'D:\XNLH\quant')

import pandas as pd
import sqlite3

# Import OLD engine (v1.2 起已归档至 archive/, 不再随 backtest 包分发)
import importlib.util as _ilu
from pathlib import Path as _Path
_old_path = _Path(__file__).resolve().parents[1] / 'archive' / 'engine_old.py'
_spec = _ilu.spec_from_file_location('engine_old', _old_path)
_mod = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
OldEngine = _mod.SLTPEngine
from trading.signal_builder import build_signal

DB = r"D:\XNLH\quant\data\alpha_os.db"
SYMBOLS = ['BTC', 'HYPE', 'ZEC']
WEIGHTS = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}
INITIAL_CAPITAL = 547.0

# Same params as backtest_cli.py
engine = OldEngine(
    fixed_sl=0.05,
    trailing_sl=0.04,
    take_profit=0.05,
    fee=0.0005,
    slippage=0.0001,
    pos_size=0.40,
    leverage=1.0,
    max_hold=4,
)

# Load data - same as backtest_cli.py
warmup_start = (pd.Timestamp('2025-06-01') - pd.Timedelta(days=30)).strftime('%Y-%m-%d')
end_str = (pd.Timestamp('2026-07-31') + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
conn = sqlite3.connect(DB)
sym_filter = ' OR '.join(f"symbol LIKE '%{s}%'" for s in SYMBOLS)
ohlcv_raw = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE ts >= '{warmup_start}' AND ts < '{end_str}' AND ({sym_filter})", conn)
oi_raw = pd.read_sql(f"SELECT * FROM open_interest WHERE ts >= '{warmup_start}' AND ts < '{end_str}' AND ({sym_filter})", conn)
conn.close()

print(f"Data loaded: {len(ohlcv_raw)} OHLCV rows, {len(oi_raw)} OI rows")

# Build signals and run engine per symbol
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

# Filter to range
all_trades.sort(key=lambda x: x['exit_time'])
in_range = [t for t in all_trades if '2025-06-01' <= t['entry_time'][:10] <= '2026-07-31']
print(f"\nTrades in range: {len(in_range)}")

# Compounding - exact same as backtest_cli.py
bal = INITIAL_CAPITAL
monthly = {}
wins = losses = 0
for t in in_range:
    w = WEIGHTS.get(t['symbol'], 1 / len(SYMBOLS))
    nr = t.get('net_return', t.get('return', 0))
    pnl = bal * w * nr
    bal += pnl
    m = t['exit_time'][:7]
    if m not in monthly:
        monthly[m] = {'start': bal - pnl, 'end': bal, 'pnl': 0.0, 'trades': 0, 'wins': 0}
    monthly[m]['end'] = bal
    monthly[m]['pnl'] += pnl
    monthly[m]['trades'] += 1
    if t.get('net_return', t.get('return', 0)) > 0:
        monthly[m]['wins'] += 1
        wins += 1
    else:
        losses += 1

print("\n" + "=" * 74)
print("  OLD ENGINE COMPOUNDING RETURNS")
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
print(f"\n  (NEW engine: Start=$547.00  End=$159,225.89  TotalReturn=+29008.94%  WR=70.8%)")

# Compare July specifically
print("\n" + "=" * 74)
print("  JULY COMPARISON (OLD vs NEW engine)")
print("=" * 74)
july = monthly.get('2026-07', {})
if july:
    print(f"  OLD engine: Start=${july['start']:,.2f}  End=${july['end']:,.2f}  PnL=${july['pnl']:>+,.2f}  Ret={(july['end']/july['start']-1)*100:>+.2f}%  WR={july['wins']/july['trades']*100:.1f}%")
    print(f"  NEW engine: Start=$184,018.91  End=$159,225.89  PnL=$-24,793.02  Ret=-13.47%  WR=44.3%")
