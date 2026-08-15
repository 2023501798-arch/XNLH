#!/usr/bin/env python3
"""
Single-symbol backtest — RAW (no gate), from earliest data to now.
Just answer: does the OI signal make money or not on each symbol?
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')

import sqlite3
import pandas as pd, numpy as np
from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine

DB = 'd:/XNLH/data/alpha_os.db'

V18 = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6, bars_per_year=1460,
    pos_size=0.33, leverage=1.0,
)

conn = sqlite3.connect(DB)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

engine = SLTPEngine(**V18)

SYMBOLS = ['HYPE', 'ZEC', 'ETH', 'BTC']

print("=" * 80)
print("  SINGLE-SYMBOL RAW BACKTEST (no gate, full history)")
print("  Factor: oiv_chg_6h (lookback=24, threshold=20)")
print("=" * 80)
print(f"{'Symbol':<8} {'Range':<37} {'Bars':>6} {'Trades':>7} {'WR':>6} {'PF':>6} {'Ret%':>9} {'MDD%':>7}")
print("-" * 85)

for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        print(f"{sym:<8} No data")
        continue
    
    stats, trades, equity = engine.run(d6, d6['signal'])
    n = len(trades)
    wins = len([t for t in trades if t['net_return'] > 0])
    wr = wins / n * 100 if n > 0 else 0
    gp = sum(t['capital_return'] for t in trades if t['capital_return'] > 0)
    gl = abs(sum(t['capital_return'] for t in trades if t['capital_return'] <= 0))
    pf = gp / gl if gl > 0 else float('inf')
    
    cap = 547.0
    for t in sorted(trades, key=lambda x: x['exit_idx']):
        cap *= (1 + t['capital_return'])
    ret = (cap / 547.0 - 1) * 100
    mdd = stats.get('MDD%', 0)
    
    range_str = f"{d6.index[0].strftime('%Y-%m-%d')} -> {d6.index[-1].strftime('%Y-%m-%d')}"
    print(f"{sym:<8} {range_str:<37} {len(d6):>6} {n:>7} {wr:>5.1f}% {pf:>6.2f} {ret:>+8.1f}% {mdd:>7.1f}%")
    
    # Yearly
    yearly = {}
    for t in trades:
        ei = t['entry_idx']
        if ei < len(d6):
            ts = d6.index[ei]
            yr = str(ts.year)
        else:
            yr = '?'
        if yr not in yearly:
            yearly[yr] = {'n':0, 'w':0, 'ret':0}
        yearly[yr]['n'] += 1
        if t['net_return'] > 0:
            yearly[yr]['w'] += 1
        yearly[yr]['ret'] += t['capital_return']
    
    print(f"         Yearly: ", end="")
    parts = []
    for yr in sorted(yearly.keys()):
        d = yearly[yr]
        wr_y = d['w']/d['n']*100 if d['n'] > 0 else 0
        parts.append(f"{yr}:{d['n']}t/{wr_y:.0f}%WR/{d['ret']*100:+.0f}%")
    print(" | ".join(parts))
    print()

print("=" * 80)
print("  DONE.")
print("=" * 80)
