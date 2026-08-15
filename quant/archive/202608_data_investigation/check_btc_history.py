#!/usr/bin/env python3
"""Check BTC data history and what the old backtests actually used."""
import sqlite3

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)

for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    oh = conn.execute(f"SELECT min(ts), max(ts), count(*) FROM ohlcv_1h WHERE symbol='{sym}'").fetchone()
    oi = conn.execute(f"SELECT min(ts), max(ts), count(*) FROM open_interest WHERE symbol='{sym}'").fetchone()
    print(f"{sym}:")
    print(f"  OHLCV: {oh[0]} -> {oh[1]} ({oh[2]} rows)")
    print(f"  OI:    {oi[0]} -> {oi[1]} ({oi[2]} rows)")
    
    # Check what period has BOTH OHLCV and OI
    both_start = conn.execute(f"""
        SELECT max(a.ts) FROM 
        (SELECT min(ts) as ts FROM ohlcv_1h WHERE symbol='{sym}') a,
        (SELECT min(ts) as ts FROM open_interest WHERE symbol='{sym}') b
    """).fetchone()[0]
    print(f"  Both start at: {both_start}")

# Also check: what did the OLD backtest scripts use?
# full_backtest_4yr.py used: START='2021-12-01', END='2025-06-01', symbols=['BTC','ETH','ZEC']
# gated_backtest_4yr.py used: same period, same symbols
# single_symbol_gated_backtest.py used: full history, symbols=['BTC','ETH','ZEC']

print("\n\n=== What the old scripts used ===")
print("full_backtest_4yr.py:    2021-12-01 -> 2025-06-01, BTC+ETH+ZEC, NO gate")
print("gated_backtest_4yr.py:   2021-12-01 -> 2025-06-01, BTC+ETH+ZEC, RegimeGate")
print("single_symbol_gated_bt:  full history,           BTC+ETH+ZEC, RegimeGate")
print("run_full_backtest.py:    2025-06-01 -> now,       HYPE+ZEC+ETH, RegimeGate")

# Check if there's a DECISIONS.md about BTC being removed
print("\n\n=== Checking DECISIONS.md for BTC removal ===")
import os
dec_path = 'd:/XNLH/quant/docs/DECISIONS.md'
if os.path.exists(dec_path):
    with open(dec_path, 'r', encoding='utf-8') as f:
        content = f.read()
    # Find BTC-related decisions
    lines = content.split('\n')
    for i, line in enumerate(lines):
        if 'BTC' in line and ('remove' in line.lower() or 'remov' in line.lower() or 'TP' in line or 'DEC-' in line):
            # Print surrounding context
            start = max(0, i-2)
            end = min(len(lines), i+5)
            for j in range(start, end):
                print(f"  {j}: {lines[j]}")
            print()

conn.close()
