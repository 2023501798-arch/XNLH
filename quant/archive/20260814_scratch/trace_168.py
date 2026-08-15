# -*- coding: utf-8 -*-
"""
The real question: with nearly identical signals (673 vs 667 gated),
why does one backtest produce 168 trades and the other 601?

Hypothesis: the original run_full_backtest.py loads ALL data (from 2020),
runs IC from the beginning, and the equity curve starts from 2025-06.
The fixed version also starts from 2025-06 but with different IC.

Let me trace: run the ORIGINAL run_full_backtest.py exactly as written,
and count how many signals exist vs how many trades are produced.
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3, pandas as pd, numpy as np, math
from scipy.stats import spearmanr
from backtest.portfolio_engine import PortfolioBacktestEngine
from trading.signal_builder import build_signal
from trading.strategy_config import get_step_size, get_min_qty, get_min_cost

DB_ALPHA = 'd:/XNLH/data/alpha_os.db'
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516

SYMBOLS = ['HYPE', 'ZEC', 'ETH']
WEIGHTS = {'HYPE': 1/3, 'ZEC': 1/3, 'ETH': 1/3}

conn = sqlite3.connect(DB_ALPHA)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

# EXACT replication of run_full_backtest.py
data_dict = {}
for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    # OLD IC: [i-28:i]
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0
    
    signal_gated = d6['signal'].astype(int).copy()
    for i in range(len(d6)):
        if signal_gated.iloc[i] != 0:
            ic = ic_7d.iloc[i]
            act = d6['activity'].iloc[i]
            if np.isnan(ic) or np.isnan(act) or not (ic > IC_THRESHOLD and act >= ACTIVITY_THRESHOLD):
                signal_gated.iloc[i] = 0
    
    d6['signal'] = signal_gated
    mask = d6.index >= pd.Timestamp('2025-06-01', tz='UTC')
    d6 = d6[mask].copy()
    data_dict[sym] = d6
    
    mask_2026 = d6.index >= pd.Timestamp('2026-01-01', tz='UTC')
    gl = int((d6.loc[mask_2026, 'signal'] == 1).sum())
    gs = int((d6.loc[mask_2026, 'signal'] == -1).sum())
    print(f"  {sym}: {len(d6)} bars, gated LONG={gl} SHORT={gs} total={gl+gs}")

# Run engine
engine = PortfolioBacktestEngine(
    weights=WEIGHTS,
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
    stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    max_positions=3, sweep_last_position=True, sweep_reserve=0.98,
    kill_switch_dd=0.10, kill_switch_daily_loss=0.05,
    kill_switch_cooldown_bars=2, initial_capital=547.4,
)

result = engine.run(data_dict)
trades = result['trades']
equity = result['equity']
ks = result['kill_switch']

# Count trades in 2026.1-7.31
start = pd.Timestamp('2026-01-01', tz='UTC')
end = pd.Timestamp('2026-07-31 23:59:59', tz='UTC')
trades_2026 = []
for t in trades:
    sym = t['symbol']
    entry_ts = data_dict[sym].index[t['entry_idx']] if t['entry_idx'] < len(data_dict[sym]) else None
    if entry_ts and start <= entry_ts <= end:
        trades_2026.append(t)

total_gated = sum(int((data_dict[s].loc[(data_dict[s].index >= start) & (data_dict[s].index <= end), 'signal'] != 0).sum()) for s in SYMBOLS)

print(f"\n{'='*60}")
print(f"ORIGINAL run_full_backtest.py replication")
print(f"{'='*60}")
print(f"  Gated signals in 2026.1-7.31: {total_gated}")
print(f"  Total trades (all history):   {len(trades)}")
print(f"  Trades in 2026.1-7.31:        {len(trades_2026)}")
print(f"  KillSwitch: {ks['triggers']} triggers, {ks['halted_bars']} bars")
print(f"  Equity: ${equity.iloc[0]:.2f} -> ${equity.iloc[-1]:.2f}")

# Show first 20 trades to see what's happening
print(f"\n  First 20 trades (all history):")
for i, t in enumerate(trades[:20]):
    sym = t['symbol']
    entry_ts = data_dict[sym].index[t['entry_idx']]
    exit_ts = data_dict[sym].index[t['exit_idx']] if t['exit_idx'] < len(data_dict[sym]) else '?'
    d = 'L' if t['direction'] == 1 else 'S'
    eq_idx = min(t['exit_idx'], len(equity)-1)
    print(f"    {i+1:>3} {sym:<5} {d} {entry_ts} -> {exit_ts} {t['exit_type']:<16} ret={t['capital_return']*100:+.2f}% eq=${equity.iloc[eq_idx]:.2f}")

# Show trades around 2026-01-01
print(f"\n  Trades around 2026-01-01:")
for t in trades:
    sym = t['symbol']
    entry_ts = data_dict[sym].index[t['entry_idx']]
    if abs((entry_ts - start).total_seconds()) < 7 * 86400:  # within 1 week
        i_idx = trades.index(t)
        eq_idx = min(t['exit_idx'], len(equity)-1)
        print(f"    #{i_idx+1} {sym:<5} {'L' if t['direction']==1 else 'S'} {entry_ts} {t['exit_type']:<16} ret={t['capital_return']*100:+.2f}% eq=${equity.iloc[eq_idx]:.2f}")
