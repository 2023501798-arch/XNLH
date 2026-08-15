import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3
import pandas as pd, numpy as np
from scipy.stats import spearmanr
from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

# Let's inspect BTC and ETH
print("=" * 85)
print("  DETAILED ANALYSIS: 2021-2025.5 vs 2025.5-2026.8")
print("=" * 85)

for sym in ['BTC', 'ETH']:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        continue
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['period'] = np.where(d6.index < '2025-06-01', '2021-2025.5 (Historical)', '2025.5-2026.8 (Live)')
    
    print(f"\n[{sym}] Analysis across periods:")
    for period, grp in d6.groupby('period'):
        v = grp.dropna(subset=['oi_chg', 'fwd_ret'])
        ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
        
        longs = grp[grp['signal'] == 1]
        shorts = grp[grp['signal'] == -1]
        
        long_ret = longs['fwd_ret'].mean() * 100 if len(longs) > 0 else 0
        short_ret = shorts['fwd_ret'].mean() * 100 if len(shorts) > 0 else 0
        long_wr = (longs['fwd_ret'] > 0).mean() * 100 if len(longs) > 0 else 0
        short_wr = (shorts['fwd_ret'] < 0).mean() * 100 if len(shorts) > 0 else 0
        
        print(f"  {period}:")
        print(f"    Bars: {len(grp)} | 6H IC: {ic:+.4f}")
        print(f"    LONG:  n={len(longs):<4} avg_fwd_ret={long_ret:+.2f}% win_rate={long_wr:.1f}%")
        print(f"    SHORT: n={len(shorts):<4} avg_fwd_ret={short_ret:+.2f}% win_rate={short_wr:.1f}% (for short, price drop is win)")
