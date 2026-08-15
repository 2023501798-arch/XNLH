# -*- coding: utf-8 -*-
"""Find the REAL reason: why 168 trades vs 600 trades."""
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

# Run BOTH versions and compare signal arrays directly
for version_name, ic_shift in [("OLD (lookahead)", 0), ("NEW (fixed)", 6)]:
    data_dict = {}
    for sym in SYMBOLS:
        d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
        d6 = d6.copy()
        d6['oi_chg'] = d6['oiv'].pct_change(1)
        d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
        d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
        
        ic_7d = pd.Series(np.nan, index=d6.index)
        start_i = 28 if ic_shift == 0 else 34
        for i in range(start_i, len(d6)):
            chunk = d6.iloc[i-28-ic_shift:i-ic_shift] if ic_shift > 0 else d6.iloc[i-28:i]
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
    
    # Total signal count in 2026
    total_signals = 0
    for sym in SYMBOLS:
        d = data_dict[sym]
        mask_2026 = (d.index >= start) & (d.index <= end)
        total_signals += (d['signal'][mask_2026] != 0).sum()
    
    print(f"\n{'='*60}")
    print(f"  {version_name}")
    print(f"{'='*60}")
    print(f"  Signals in 2026.1-7.31: {total_signals}")
    print(f"  Trades in 2026.1-7.31:  {len(trades_2026)}")
    print(f"  Total trades (all):     {len(trades)}")
    print(f"  KillSwitch: {ks['triggers']} triggers, {ks['halted_bars']} bars")
    print(f"  Equity start: ${equity.iloc[0]:.2f}")
    print(f"  Equity end:   ${equity.iloc[-1]:.2f}")
    
    # Show first 10 trades: entry time, symbol, direction
    print(f"\n  First 10 trades (all history):")
    for i, t in enumerate(trades[:10]):
        sym = t['symbol']
        entry_ts = data_dict[sym].index[t['entry_idx']]
        d = 'L' if t['direction'] == 1 else 'S'
        print(f"    {i+1:>3} {sym:<5} {d} {entry_ts}  exit_type={t['exit_type']}  ret={t['capital_return']*100:.2f}%")
