# -*- coding: utf-8 -*-
"""Direct diff: OLD signal array vs NEW signal array, find every bar where they disagree."""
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

    # OLD IC: [i-28 : i]
    ic_old = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_old.iloc[i] = ic if not np.isnan(ic) else 0

    # NEW IC: [i-34 : i-6]
    ic_new = pd.Series(np.nan, index=d6.index)
    for i in range(34, len(d6)):
        chunk = d6.iloc[i-34:i-6]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_new.iloc[i] = ic if not np.isnan(ic) else 0

    # Gate
    old_sig = d6['signal'].astype(int).copy()
    new_sig = d6['signal'].astype(int).copy()
    for i in range(len(d6)):
        if old_sig.iloc[i] != 0:
            ic = ic_old.iloc[i]
            act = d6['activity'].iloc[i]
            if np.isnan(ic) or np.isnan(act) or not (ic > IC_THRESHOLD and act >= ACTIVITY_THRESHOLD):
                old_sig.iloc[i] = 0
        if new_sig.iloc[i] != 0:
            ic = ic_new.iloc[i]
            act = d6['activity'].iloc[i]
            if np.isnan(ic) or np.isnan(act) or not (ic > IC_THRESHOLD and act >= ACTIVITY_THRESHOLD):
                new_sig.iloc[i] = 0

    # Find disagreements in 2026.1-7.31
    mask = (d6.index >= pd.Timestamp('2026-01-01', tz='UTC')) & (d6.index <= pd.Timestamp('2026-07-31', tz='UTC'))

    diffs = []
    mask_np = np.asarray(mask)
    for i in range(len(d6)):
        if not mask_np[i]:
            continue
        if old_sig.iloc[i] != new_sig.iloc[i]:
            diffs.append({
                'ts': d6.index[i],
                'old': int(old_sig.iloc[i]),
                'new': int(new_sig.iloc[i]),
                'ic_old': ic_old.iloc[i],
                'ic_new': ic_new.iloc[i],
                'activity': d6['activity'].iloc[i],
            })

    print(f"\n{'='*70}")
    print(f"{sym} — {len(diffs)} bars where signals differ (2026.1-7.31)")
    print(f"{'='*70}")
    for d in diffs:
        print(f"  {d['ts']}  OLD={d['old']:+d} NEW={d['new']:+d}  ic_old={d['ic_old']:.4f} ic_new={d['ic_new']:.4f} act={d['activity']:.6f}")
