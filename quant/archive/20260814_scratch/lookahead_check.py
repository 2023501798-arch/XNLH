# -*- coding: utf-8 -*-
"""Check for lookahead bias in the backtest IC calculation."""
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

print("=" * 70)
print("LOOK-AHEAD BIAS ANALYSIS")
print("=" * 70)

for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    # The IC calculation in the backtest:
    # for i in range(28, len(d6)):
    #     chunk = d6.iloc[i-28:i]
    #     v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
    #     ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
    #     ic_7d.iloc[i] = ic
    
    # The IC at position i uses chunk = d6.iloc[i-28:i]
    # This chunk contains fwd_ret values which are computed as:
    #   fwd_ret[i] = close[i+6] / close[i] - 1
    # 
    # So chunk.iloc[j]['fwd_ret'] uses close[j+6]
    # For j = i-1 (the last row in the chunk), fwd_ret uses close[i+5]
    # This means IC at bar i uses future prices up to bar i+5 !!
    #
    # In LIVE trading, this is OK because:
    #   - IC is computed AFTER bar i-1 has closed
    #   - fwd_ret for bar i-1 needs close[i+5] which is 30h in the future
    #   - But in live, the IC at bar i is only used to gate signals AT bar i
    #   - The signal at bar i uses data up to bar i (no future)
    #   - The IC at bar i uses fwd_ret up to bar i-1 (which needs close[i+5])
    #   - So IC uses data 30h into the future from bar i-1's perspective
    #
    # WAIT - this IS a problem in live too! In live:
    #   - At bar i, we compute IC using the last 28 bars
    #   - The last bar in the IC window is bar i-1
    #   - fwd_ret[i-1] = close[i+5] / close[i-1] - 1
    #   - But close[i+5] is 30h in the FUTURE from bar i-1!
    #   - In live, this data DOESN'T EXIST YET when bar i starts!
    
    # Actually wait - in LIVE, the RegimeGate uses a DIFFERENT approach:
    # regime_gate._calc_ic() computes fwd_ret and then takes d6.iloc[-28:]
    # But the LAST bar's fwd_ret needs 6 bars ahead - which ISN'T AVAILABLE yet
    # So the last bar's fwd_ret is NaN, and dropna removes it
    # The IC window effectively uses bars that are 6+ bars behind the current
    
    # Let me check: in live, what's the actual IC window?
    # d6 = data.resample('6h').last().dropna()
    # d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    # d6 = d6.dropna(subset=['oi_chg', 'fwd_ret'])  # ← This removes rows where fwd_ret is NaN
    # recent = d6.iloc[-28:]  # ← Takes last 28 rows AFTER dropping NaN fwd_ret
    
    # So in LIVE: the IC window excludes the last 6 bars (because their fwd_ret is NaN)
    # The IC at time T uses data from bars [T-34, T-6] (28 bars, shifted back by 6)
    
    # In BACKTEST: the IC at bar i uses d6.iloc[i-28:i]
    # But d6.iloc[i-1]['fwd_ret'] = close[i+5] / close[i-1] - 1
    # This is NOT NaN because in the backtest, ALL fwd_ret values are precomputed!
    # The backtest does NOT dropna before computing IC!
    
    # THIS IS THE BUG:
    # In live: IC window = [T-34, T-6] (because last 6 bars have NaN fwd_ret)
    # In backtest: IC window = [T-28, T-1] (fwd_ret is precomputed with future data)
    # The backtest IC uses 6 bars of FUTURE data that live doesn't have!
    
    print(f"\n{sym}:")
    
    # Count how many fwd_ret values are NaN in the last 10 bars
    last_10 = d6.tail(10)
    print(f"  Last 10 bars fwd_ret NaN count: {last_10['fwd_ret'].isna().sum()}")
    print(f"  Last 10 bars fwd_ret values:")
    for ts, row in last_10.iterrows():
        print(f"    {ts}  fwd_ret={row['fwd_ret']:.6f}  close={row['close']:.4f}")
    
    # In the backtest IC calculation, at bar i, chunk = d6.iloc[i-28:i]
    # The last row (i-1) has fwd_ret = close[i+5]/close[i-1] - 1
    # This uses close[i+5] which is 30h into the future!
    
    # Check: what does the live regime_gate do differently?
    # Live: d6.dropna(subset=['oi_chg', 'fwd_ret']) removes last 6 bars
    # Then takes .iloc[-28:]
    # So live IC at time T uses bars [T-34, T-6], NOT [T-28, T-1]
    
    # The backtest should do the same: shift the IC window back by 6 bars
    # IC at bar i should use d6.iloc[i-34:i-6] (not d6.iloc[i-28:i])
    
    # Let's verify by checking the actual IC values
    
    # Backtest IC (current logic - with look-ahead)
    ic_7d_bt = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d_bt.iloc[i] = ic if not np.isnan(ic) else 0
    
    # Live IC (correct logic - no look-ahead, shifted back by 6)
    ic_7d_live = pd.Series(np.nan, index=d6.index)
    for i in range(34, len(d6)):
        chunk = d6.iloc[i-34:i-6]  # Shift back by 6 bars
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d_live.iloc[i] = ic if not np.isnan(ic) else 0
    
    # Compare in the 2026.1-7.31 range
    mask = d6.index >= pd.Timestamp('2026-01-01', tz='UTC')
    bt_vals = ic_7d_bt[mask].dropna()
    live_vals = ic_7d_live[mask].dropna()
    
    # Count where IC passes threshold
    bt_pass = (bt_vals > IC_THRESHOLD).sum()
    live_pass = (live_vals > IC_THRESHOLD).sum()
    
    print(f"  2026.1-7.31 IC comparison:")
    print(f"    Backtest IC > 0.10: {bt_pass} bars ({bt_pass/len(bt_vals)*100:.1f}%)")
    print(f"    Live IC > 0.10:     {live_pass} bars ({live_pass/len(live_vals)*100:.1f}%)")
    
    # Find bars where they disagree
    common = bt_vals.index.intersection(live_vals.index)
    disagree = (bt_vals[common] > IC_THRESHOLD) != (live_vals[common] > IC_THRESHOLD)
    print(f"    Disagreements: {disagree.sum()} bars")
    
    # Show some examples
    if disagree.sum() > 0:
        for ts in common[disagree][:5]:
            print(f"      {ts}: BT_IC={bt_vals[ts]:.4f} LIVE_IC={live_vals[ts]:.4f}")
