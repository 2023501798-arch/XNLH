# -*- coding: utf-8 -*-
"""Compare old IC (lookahead) vs new IC (fixed) to understand the difference."""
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

conn = sqlite3.connect(DB_ALPHA)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

for sym in ['HYPE', 'ZEC', 'ETH']:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    # OLD IC (lookahead: window [i-28:i])
    ic_old = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_old.iloc[i] = ic if not np.isnan(ic) else 0
    
    # NEW IC (fixed: window [i-34:i-6])
    ic_new = pd.Series(np.nan, index=d6.index)
    for i in range(34, len(d6)):
        chunk = d6.iloc[i-34:i-6]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_new.iloc[i] = ic if not np.isnan(ic) else 0
    
    # Gate signals in 2026.1-7.31
    start_ts = pd.Timestamp('2026-01-01', tz='UTC')
    end_ts = pd.Timestamp('2026-07-31', tz='UTC')
    
    old_gated = d6['signal'].astype(int).copy()
    new_gated = d6['signal'].astype(int).copy()
    
    for i in range(len(d6)):
        ts = d6.index[i]
        if ts < start_ts or ts > end_ts:
            continue
        if d6['signal'].iloc[i] != 0:
            act = d6['activity'].iloc[i]
            oi = ic_old.iloc[i]
            ni = ic_new.iloc[i]
            
            if np.isnan(oi) or np.isnan(act) or not (oi > IC_THRESHOLD and act >= ACTIVITY_THRESHOLD):
                old_gated.iloc[i] = 0
            if np.isnan(ni) or np.isnan(act) or not (ni > IC_THRESHOLD and act >= ACTIVITY_THRESHOLD):
                new_gated.iloc[i] = 0
    
    # Count in 2026.1-7.31
    mask = (d6.index >= start_ts) & (d6.index <= end_ts)
    
    raw_long = int((d6['signal'][mask] == 1).sum())
    raw_short = int((d6['signal'][mask] == -1).sum())
    old_long = int((old_gated[mask] == 1).sum())
    old_short = int((old_gated[mask] == -1).sum())
    new_long = int((new_gated[mask] == 1).sum())
    new_short = int((new_gated[mask] == -1).sum())
    
    # IC comparison
    old_ic_vals = ic_old[mask].dropna()
    new_ic_vals = ic_new[mask].dropna()
    
    print(f"\n{'='*70}")
    print(f"{sym} — 2026.01.01 ~ 2026.07.31")
    print(f"{'='*70}")
    print(f"  Raw signals:      LONG={raw_long:>4}  SHORT={raw_short:>4}  Total={raw_long+raw_short:>4}")
    print(f"  OLD gated (BT):   LONG={old_long:>4}  SHORT={old_short:>4}  Total={old_long+old_short:>4}")
    print(f"  NEW gated (Live): LONG={new_long:>4}  SHORT={new_short:>4}  Total={new_long+new_short:>4}")
    print(f"  OLD IC > 0.10:    {int((old_ic_vals > IC_THRESHOLD).sum())}/{len(old_ic_vals)} bars ({(old_ic_vals > IC_THRESHOLD).sum()/len(old_ic_vals)*100:.1f}%)")
    print(f"  NEW IC > 0.10:    {int((new_ic_vals > IC_THRESHOLD).sum())}/{len(new_ic_vals)} bars ({(new_ic_vals > IC_THRESHOLD).sum()/len(new_ic_vals)*100:.1f}%)")
    print(f"  OLD IC mean:      {old_ic_vals.mean():.4f}")
    print(f"  NEW IC mean:      {new_ic_vals.mean():.4f}")
