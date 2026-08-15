# -*- coding: utf-8 -*-
"""Analyze exit types in the backtest."""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3, pandas as pd, numpy as np, math
from scipy.stats import spearmanr
from backtest.portfolio_engine import PortfolioBacktestEngine
from trading.signal_builder import build_signal

DB_ALPHA = 'd:/XNLH/data/alpha_os.db'
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516

SYMBOLS = ['HYPE', 'ZEC', 'ETH']
WEIGHTS = {'HYPE': 1/3, 'ZEC': 1/3, 'ETH': 1/3}

conn = sqlite3.connect(DB_ALPHA)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

data_dict = {}
for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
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
trades_all = result['trades']

# Filter to 2026.1.1-7.31
start = pd.Timestamp('2026-01-01', tz='UTC')
end = pd.Timestamp('2026-07-31 23:59:59', tz='UTC')

trades = []
for t in trades_all:
    sym = t['symbol']
    entry_ts = data_dict[sym].index[t['entry_idx']] if t['entry_idx'] < len(data_dict[sym]) else None
    if entry_ts and start <= entry_ts <= end:
        t['entry_ts'] = entry_ts
        trades.append(t)

# Analyze exit types
from collections import Counter
exit_types = Counter(t.get('exit_type', 'unknown') for t in trades)

print("=" * 60)
print("Exit Type Distribution (168 trades)")
print("=" * 60)
for etype, count in exit_types.most_common():
    # Calculate avg return for this exit type
    sub = [t for t in trades if t.get('exit_type') == etype]
    avg_ret = np.mean([t.get('capital_return', 0) for t in sub]) * 100
    total_ret = sum(t.get('capital_return', 0) for t in sub) * 100
    wins = len([t for t in sub if t.get('capital_return', 0) > 0])
    print(f"  {etype:<20} {count:>4} ({count/len(trades)*100:.1f}%)  WR={wins/count*100:.1f}%  avg={avg_ret:+.2f}%  total={total_ret:+.2f}%")

# Also check: what are the SL/TP parameters?
print(f"\n{'='*60}")
print("Risk Parameters:")
print(f"  fixed_sl:      {engine.fixed_sl} ({engine.fixed_sl*100}%)")
print(f"  trailing_sl:   {engine.trailing_sl} ({engine.trailing_sl*100}%)")
print(f"  take_profit:   {engine.take_profit} ({engine.take_profit*100}%)")
print(f"  max_hold bars: {engine.max_hold} (= {engine.max_hold * engine.bar_hours}h)")

# Check the position sizing - is it too small for SL/TP to trigger?
print(f"\n{'='*60}")
print("Position sizing analysis (first 10 trades):")
print(f"{'#':>3} {'sym':<5} {'dir':<5} {'entry_price':>12} {'qty':>12} {'locked$':>10} {'pos_size':>10} {'entry_eq':>10} {'stop':>12} {'tp':>12}")
for i, t in enumerate(trades[:10]):
    print(f"{i+1:>3} {t['symbol']:<5} {'L' if t['direction']==1 else 'S':<5} {t.get('entry_price',0):>12.4f} {t.get('pos_size',0):>10.4f} {'':>10} {t.get('pos_size',0):>10.4f} {'':>10} {'':>12} {'':>12}")

# Check actual stop and TP prices
print(f"\n{'='*60}")
print("Stop/TP prices (first 10 trades):")
for i, t in enumerate(trades[:10]):
    sym = t['symbol']
    entry_idx = t['entry_idx']
    d = data_dict[sym]
    if entry_idx < len(d):
        bar = d.iloc[entry_idx]
        entry_price = t['entry_price']
        direction = t['direction']
        stop = entry_price * (1 - engine.fixed_sl * direction)
        tp = entry_price + engine.take_profit * entry_price * direction
        print(f"  {i+1:>3} {sym:<5} {'LONG' if direction==1 else 'SHORT':<5} entry={entry_price:.4f} stop={stop:.4f} tp={tp:.4f} exit={t['exit_price']:.4f} type={t['exit_type']}")

# Position value analysis
print(f"\n{'='*60}")
print("Position value vs equity (first 10 trades):")
for i, t in enumerate(trades[:10]):
    locked = t.get('pos_size', 0)  # This is locked/entry_equity ratio
    print(f"  {i+1:>3} {t['symbol']:<5} pos_size={locked:.4f} ({locked*100:.1f}% of entry equity)")
