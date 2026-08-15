# -*- coding: utf-8 -*-
"""Check equity curve from the fixed backtest to understand the exponential growth."""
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
    
    # FIXED IC: [i-34:i-6]
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(34, len(d6)):
        chunk = d6.iloc[i-34:i-6]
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
equity = result['equity']
trades = result['trades']

# Sample equity at key points
print("=== Equity Curve (fixed IC) ===")
print(f"  Initial: ${equity.iloc[0]:.2f}")
checkpoints = [
    pd.Timestamp('2025-07-01', tz='UTC'),
    pd.Timestamp('2025-09-01', tz='UTC'),
    pd.Timestamp('2025-11-01', tz='UTC'),
    pd.Timestamp('2026-01-01', tz='UTC'),
    pd.Timestamp('2026-03-01', tz='UTC'),
    pd.Timestamp('2026-05-01', tz='UTC'),
    pd.Timestamp('2026-07-01', tz='UTC'),
    pd.Timestamp('2026-07-31', tz='UTC'),
]
for cp in checkpoints:
    idx = equity.index.get_indexer([cp], method='nearest')[0]
    if idx >= 0 and idx < len(equity):
        eq = equity.iloc[idx]
        # Count trades up to this point
        n_trades = sum(1 for t in trades if t['entry_idx'] <= idx)
        print(f"  {cp.strftime('%Y-%m-%d')}: ${eq:>14,.2f}  ({n_trades} trades so far)")

# Monthly return breakdown
print(f"\n=== Monthly Returns ===")
monthly_eq = equity.resample('ME').last()
monthly_ret = monthly_eq.pct_change() * 100
print(f"  {'Month':<10} {'Equity$':>15} {'Return%':>10}")
for ts, eq in monthly_eq.items():
    ret = monthly_ret.get(ts, 0)
    print(f"  {ts.strftime('%Y-%m'):<10} {eq:>15,.2f} {ret:>9.2f}%")

# Average trade return
avg_ret = np.mean([t['capital_return'] for t in trades]) * 100
print(f"\n  Avg trade return: {avg_ret:.3f}%")
print(f"  Total trades: {len(trades)}")
print(f"  Win rate: {sum(1 for t in trades if t['capital_return'] > 0)/len(trades)*100:.1f}%")

# Check: is the growth realistic? 
# With 33% position size and 5% TP, each TP adds ~1.67% to portfolio
# With 77% WR and PF 6.74, the edge is huge
# 600 trades * avg 1.9% return = ~11x in 7 months... with compounding
print(f"\n  Sanity check:")
print(f"  If avg trade return = {avg_ret:.3f}%, over {len(trades)} trades:")
print(f"  Simple: (1+{avg_ret/100:.5f})^{len(trades)} = {(1+avg_ret/100)**len(trades):.0f}x")
print(f"  But position size is ~33%, so effective per-trade = {avg_ret*0.33:.3f}%")
print(f"  Simple: (1+{avg_ret/100*0.33:.5f})^{len(trades)} = {(1+avg_ret/100*0.33)**len(trades):.0f}x")
