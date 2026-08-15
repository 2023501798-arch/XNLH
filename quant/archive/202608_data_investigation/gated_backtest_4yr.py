#!/usr/bin/env python3
"""
4.7年带门控全量回测 — RegimeGate + PortfolioBacktestEngine
BTC + ETH + ZEC, 2021-12 ~ 2025-06
门控: ic_7d > 0.10 AND activity >= 1.452%
"""
import sys, os
sys.path.insert(0, '/opt/xnlh')
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

import sqlite3, math
import pandas as pd, numpy as np
from scipy.stats import spearmanr
from backtest.portfolio_engine import PortfolioBacktestEngine
from trading.signal_builder import build_signal
from trading.strategy_config import get_step_size, get_min_qty, get_min_cost

DB_ALPHA = '/opt/xnlh/data/alpha_os.db'
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516

SYMBOLS = ['BTC', 'ETH', 'ZEC']
WEIGHTS = {'BTC': 1/3, 'ETH': 1/3, 'ZEC': 1/3}

START = '2021-12-01'
END = '2025-06-01'

# Load data
conn = sqlite3.connect(DB_ALPHA)
ohlcv_raw = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE ts >= '{START}' AND ts < '{END}'", conn)
oi_raw = pd.read_sql(f"SELECT * FROM open_interest WHERE ts >= '{START}' AND ts < '{END}'", conn)
conn.close()

print(f"Data: OHLCV={len(ohlcv_raw)}, OI={len(oi_raw)}")
print(f"Period: {START} → {END}")
print(f"Symbols: {SYMBOLS}")
print(f"Gate: IC > {IC_THRESHOLD} AND activity >= {ACTIVITY_THRESHOLD}")
print()

# Build signal + compute IC + activity + gate
print("Computing signals + IC + activity + gating...")
data_dict = {}
gate_stats = {}

for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        print(f"  {sym}: No data")
        continue
    d6 = d6.copy()
    
    # OI change and forward return
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    # Rolling 7-day IC (28 bars = 7 days at 6H freq)
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0
    
    # Gate the signal
    signal_raw = d6['signal'].astype(int).copy()
    signal_gated = d6['signal'].astype(int).copy()
    for i in range(len(d6)):
        if signal_gated.iloc[i] != 0:
            ic = ic_7d.iloc[i]
            act = d6['activity'].iloc[i]
            if np.isnan(ic) or np.isnan(act) or not (ic > IC_THRESHOLD and act >= ACTIVITY_THRESHOLD):
                signal_gated.iloc[i] = 0
    
    n_raw = int(signal_raw.ne(0).sum())
    n_gated = int(signal_gated.ne(0).sum())
    n_pass = n_gated
    
    print(f"  {sym}: {len(d6)} bars | raw signals={n_raw} → gated={n_gated} ({n_gated/max(n_raw,1)*100:.1f}% pass)")
    
    d6['signal'] = signal_gated
    data_dict[sym] = d6
    gate_stats[sym] = {'raw': n_raw, 'gated': n_gated}

if len(data_dict) < 2:
    print("Not enough data")
    sys.exit(1)

# Run portfolio backtest
print("\nRunning PortfolioBacktestEngine...")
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
stats = result['stats']

# Summary
n = len(trades)
wins = len([t for t in trades if t.get('capital_return', 0) > 0])
losses = n - wins
gp = sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) > 0)
gl = abs(sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) <= 0))
pf = gp / gl if gl > 0 else float('inf')
wr = wins / n * 100 if n > 0 else 0
ret_pct = (equity.iloc[-1] / 547.4 - 1) * 100
mdd_pct = stats.get('MDD%', 0)

print(f"\n{'='*74}")
print(f"  GATED PORTFOLIO BACKTEST — {START} → {END}")
print(f"  BTC + ETH + ZEC, equal weight 1/3")
print(f"{'='*74}")
print(f"  Trades: {n} ({wins}W / {losses}L)")
print(f"  Win Rate: {wr:.1f}%")
print(f"  Profit Factor: {pf:.2f}")
print(f"  Total Return: {ret_pct:+.1f}%")
print(f"  Final Equity: ${equity.iloc[-1]:.2f}")
print(f"  Max Equity: ${equity.max():.2f}")
print(f"  Min Equity: ${equity.min():.2f}")
print(f"  MDD: {mdd_pct:.1f}%")
print(f"  Sharpe: {stats.get('Sharpe', 'N/A')}")
print(f"  Kill Switch: triggers={ks['triggers']}, halted={ks['halted_bars']} bars")

# Per-symbol
print(f"\n--- Per Symbol ---")
for sym in SYMBOLS:
    st = [t for t in trades if t.get('symbol') == sym]
    if not st:
        print(f"  {sym}: 0 trades (gate blocked all)")
        continue
    sw = len([t for t in st if t.get('capital_return', 0) > 0])
    sr = sw / len(st) * 100 if st else 0
    avg = np.mean([t.get('net_return', 0) for t in st])
    print(f"  {sym}: {len(st)} trades, WR={sr:.1f}%, avg_net={avg*100:.2f}%")

# Exit types
exit_types = {}
for t in trades:
    et = t.get('exit_type', 'unknown')
    exit_types[et] = exit_types.get(et, 0) + 1
print(f"\n  Exit Types: {exit_types}")

# Yearly breakdown
print(f"\n--- Yearly Breakdown ---")
print(f"  {'Year':<6} {'Trades':>7} {'WR':>6} {'Return%':>10} {'Equity$':>10}")
print("  " + "-" * 45)
yearly = {}
for t in trades:
    ei = t.get('entry_idx', 0)
    sym = t['symbol']
    if sym in data_dict and ei < len(data_dict[sym]):
        ts = data_dict[sym].index[ei]
        yr = str(ts.year)
    else:
        yr = 'unknown'
    if yr not in yearly:
        yearly[yr] = {'trades': 0, 'wins': 0, 'ret': 0}
    yearly[yr]['trades'] += 1
    if t.get('capital_return', 0) > 0:
        yearly[yr]['wins'] += 1
    yearly[yr]['ret'] += t.get('capital_return', 0)

for yr in sorted(yearly.keys()):
    d = yearly[yr]
    wr_y = d['wins'] / d['trades'] * 100 if d['trades'] > 0 else 0
    print(f"  {yr:<6} {d['trades']:>7} {wr_y:>5.1f}% {d['ret']*100:>+9.2f}%")

print(f"\n{'='*74}")
print(f"  COMPARE WITH UNGATED (same period):")
print(f"  Ungated: 3806 trades, WR=35.3%, Ret=-99.3%")
print(f"  Gated:   {n} trades, WR={wr:.1f}%, Ret={ret_pct:+.1f}%")
print(f"{'='*74}")
