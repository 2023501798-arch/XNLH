#!/usr/bin/env python3
"""
OI data correctness + OHLCV/OI alignment check
1. OI value sanity: is it USDT nominal? Cross-check with price
2. OI monotonicity: does OI jump wildly within normal bars?
3. OHLCV vs OI timestamp alignment: do they match exactly?
4. 6H bar construction: does resample produce correct bars?
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3
import pandas as pd, numpy as np
from scipy.stats import spearmanr

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)

print("=" * 85)
print("  OI DATA CORRECTNESS + ALIGNMENT CHECK")
print("=" * 85)

# ============================================================
# 1. OI sanity: cross-check OI magnitude vs price
# ============================================================
print("\n=== 1. OI Value Sanity (USDT vs token count) ===")
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    oh = pd.read_sql(f"SELECT ts, close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts LIMIT 5", conn)
    oi = pd.read_sql(f"SELECT ts, oi_value FROM open_interest WHERE symbol='{sym}' ORDER BY ts LIMIT 5", conn)
    
    if oh.empty or oi.empty:
        continue
    
    # If oi_value is USDT nominal, then oi_value / close ≈ token count
    # Token count should be a "reasonable" number (not billions for BTC)
    print(f"\n  {sym}:")
    for i in range(min(5, len(oh), len(oi))):
        ts_oh = oh.iloc[i]['ts']
        ts_oi = oi.iloc[i]['ts']
        close = oh.iloc[i]['close']
        oi_val = oi.iloc[i]['oi_value']
        if close > 0 and oi_val > 0:
            implied_tokens = oi_val / close
            print(f"    {ts_oh} | close={close:.2f} oi_value={oi_val:,.0f} => implied_tokens={implied_tokens:,.0f}")

# ============================================================
# 2. OI vs oi column (we know oi=token count, oi_value=USDT)
# ============================================================
print("\n=== 2. oi (tokens) vs oi_value (USDT) cross-check ===")
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    oi_df = pd.read_sql(f"SELECT ts, oi, oi_value FROM open_interest WHERE symbol='{sym}' ORDER BY ts LIMIT 5", conn)
    oh_df = pd.read_sql(f"SELECT ts, close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", conn)
    oh_indexed = oh_df.set_index('ts')['close']
    
    print(f"\n  {sym}:")
    for _, row in oi_df.iterrows():
        ts = row['ts']
        oi_tokens = row['oi']
        oi_usdt = row['oi_value']
        # Find closest OHLCV bar at or before this timestamp
        matches = oh_indexed[oh_indexed.index <= ts]
        if len(matches) > 0:
            close = matches.iloc[-1]
            computed_usdt = oi_tokens * close if oi_tokens else 0
            ratio = oi_usdt / computed_usdt if computed_usdt > 0 else 0
            print(f"    {ts} | oi={oi_tokens:,.2f} oi_value={oi_usdt:,.0f} close={close:.2f} => oi*close={computed_usdt:,.0f} ratio={ratio:.4f}")

# ============================================================
# 3. Timestamp alignment: OHLCV vs OI
# ============================================================
print("\n=== 3. OHLCV vs OI Timestamp Alignment ===")
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    oh_ts = pd.read_sql(f"SELECT ts FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", conn)
    oi_ts = pd.read_sql(f"SELECT ts FROM open_interest WHERE symbol='{sym}' ORDER BY ts", conn)
    
    oh_set = set(oh_ts['ts'].tolist())
    oi_set = set(oi_ts['ts'].tolist())
    
    overlap = oh_set & oi_set
    oh_only = oh_set - oi_set
    oi_only = oi_set - oh_set
    
    print(f"  {sym}: OHLCV={len(oh_set)} OI={len(oi_set)} overlap={len(overlap)} oh_only={len(oh_only)} oi_only={len(oi_only)}")
    
    # Show sample of misaligned timestamps
    if oh_only:
        sample = sorted(oh_only)[:3]
        print(f"    OHLCV-only (sample): {sample}")
    if oi_only:
        sample = sorted(oi_only)[:3]
        print(f"    OI-only (sample): {sample}")

# ============================================================
# 4. 6H bar construction: does build_signal align correctly?
# ============================================================
print("\n=== 4. 6H Bar Construction & Alignment ===")
from trading.signal_builder import build_signal

ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)

for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        continue
    
    # Check: does d6 have OHLCV + OI properly aligned at 6H?
    print(f"\n  {sym}: {len(d6)} 6H bars")
    print(f"    Range: {d6.index[0]} -> {d6.index[-1]}")
    
    # Sample 3 bars
    for i in [0, len(d6)//2, len(d6)-1]:
        bar = d6.iloc[i]
        ts = d6.index[i]
        print(f"    Bar {i}: {ts}")
        print(f"      OHLC: O={bar['open']:.4f} H={bar['high']:.4f} L={bar['low']:.4f} C={bar['close']:.4f}")
        print(f"      OIV: {bar['oiv']:,.0f}")
        print(f"      chg: {bar['chg']:.6f}")
        print(f"      signal: {bar['signal']}")
    
    # Check: are the 6H bars at correct boundaries? (00:00, 06:00, 12:00, 18:00 UTC)
    hours = d6.index.hour.unique()
    print(f"    Bar hours: {sorted(hours)}")
    
    # Check: any NaN in signal, oiv, chg?
    nan_oiv = d6['oiv'].isna().sum()
    nan_chg = d6['chg'].isna().sum()
    nan_sig = d6['signal'].isna().sum()
    print(f"    NaN: oiv={nan_oiv} chg={nan_chg} signal={nan_sig}")

# ============================================================
# 5. Verify signal correctness: does signal fire at correct OI extremes?
# ============================================================
print("\n=== 5. Signal Correctness (sample signals) ===")
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        continue
    
    # Find first LONG and SHORT signals
    longs = d6[d6['signal'] == 1]
    shorts = d6[d6['signal'] == -1]
    
    print(f"\n  {sym}: {len(longs)} LONG signals, {len(shorts)} SHORT signals")
    
    if len(longs) > 0:
        i = longs.index[0]
        bar = d6.loc[i]
        print(f"    First LONG at {i}:")
        print(f"      chg={bar['chg']:.6f} ph={bar['ph']:.6f} pl={bar['pl']:.6f}")
        print(f"      chg >= ph? {bar['chg'] >= bar['ph']}")
    
    if len(shorts) > 0:
        i = shorts.index[0]
        bar = d6.loc[i]
        print(f"    First SHORT at {i}:")
        print(f"      chg={bar['chg']:.6f} ph={bar['ph']:.6f} pl={bar['pl']:.6f}")
        print(f"      chg <= pl? {bar['chg'] <= bar['pl']}")

# ============================================================
# 6. Verify fwd_ret is correct (6 bars ahead)
# ============================================================
print("\n=== 6. fwd_ret Correctness ===")
for sym in ['ETH']:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        continue
    
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    
    # Check 5 random bars
    for i in [100, 500, 1000, 2000, len(d6)-10]:
        if i + 6 >= len(d6):
            continue
        close_now = d6['close'].iloc[i]
        close_6 = d6['close'].iloc[i + 6]
        expected_ret = close_6 / close_now - 1
        computed_ret = d6['fwd_ret'].iloc[i]
        match = abs(expected_ret - computed_ret) < 1e-10
        print(f"  {sym} bar {i}: close_now={close_now:.2f} close_6={close_6:.2f} expected={expected_ret:.6f} computed={computed_ret:.6f} {'OK' if match else 'FAIL'}")

conn.close()
print(f"\n{'='*85}")
print("  DONE.")
