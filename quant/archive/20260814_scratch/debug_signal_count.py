# -*- coding: utf-8 -*-
"""Debug: why does original run_full_backtest.py only have 168 trades?"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3, pandas as pd, numpy as np
from scipy.stats import spearmanr
from trading.signal_builder import build_signal

DB_ALPHA = 'd:/XNLH/data/alpha_os.db'
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516

SYMBOLS = ['HYPE', 'ZEC', 'ETH']

conn = sqlite3.connect(DB_ALPHA)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

print("=== Replicating run_full_backtest.py logic ===\n")

for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    # IC calculation (OLD - with look-ahead)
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
    
    # Count BEFORE and AFTER the mask
    total_before = (signal_gated != 0).sum()
    
    # The script applies mask: d6.index >= 2025-06-01
    mask = d6.index >= pd.Timestamp('2025-06-01', tz='UTC')
    d6_masked = d6[mask].copy()
    
    total_after = (d6_masked['signal'] != 0).sum()
    long_after = (d6_masked['signal'] == 1).sum()
    short_after = (d6_masked['signal'] == -1).sum()
    
    # Count in 2026.1-7.31 specifically
    mask_2026 = d6_masked.index >= pd.Timestamp('2026-01-01', tz='UTC')
    total_2026 = (d6_masked['signal'][mask_2026] != 0).sum()
    long_2026 = (d6_masked['signal'][mask_2026] == 1).sum()
    short_2026 = (d6_masked['signal'][mask_2026] == -1).sum()
    
    print(f"{sym}:")
    print(f"  Total gated (all history): {total_before}")
    print(f"  After 2025-06-01 mask:     {total_after} (LONG={long_after} SHORT={short_after})")
    print(f"  In 2026.1-7.31:            {total_2026} (LONG={long_2026} SHORT={short_2026})")
    
    # Show the raw signal count before gating
    d6_raw = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    mask_raw = d6_raw.index >= pd.Timestamp('2025-06-01', tz='UTC')
    raw_after = (d6_raw['signal'][mask_raw] != 0).sum()
    
    mask_2026_raw = d6_raw.index >= pd.Timestamp('2026-01-01', tz='UTC')
    raw_2026 = (d6_raw['signal'][mask_2026_raw] != 0).sum()
    
    print(f"  Raw (no gate) after 2025-06: {raw_after}")
    print(f"  Raw (no gate) 2026.1-7.31:   {raw_2026}")
    print()
