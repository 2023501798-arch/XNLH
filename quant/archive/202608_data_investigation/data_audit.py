#!/usr/bin/env python3
"""
Full data audit of alpha_os.db
1. Schema and table structure
2. OHLCV: continuity, gaps, duplicates, anomalies
3. OI: continuity, gaps, duplicates, zeros
4. Alignment: OHLCV vs OI timestamps
5. Spot vs Futures detection
6. Summary of all issues
"""
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime

DB = '/opt/xnlh/data/alpha_os.db'
conn = sqlite3.connect(DB)
cur = conn.cursor()

print('=' * 74)
print('  FULL DATA AUDIT — alpha_os.db')
print('=' * 74)

# ============================================================
# 1. SCHEMA
# ============================================================
print('\n=== 1. SCHEMA ===')
tables = cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
for t in tables:
    name = t[0]
    cols = cur.execute(f"PRAGMA table_info({name})").fetchall()
    cnt = cur.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
    print(f"  {name}: {cnt} rows")
    for c in cols:
        print(f"    {c[1]} ({c[2]})")

# ============================================================
# 2. OHLCV AUDIT
# ============================================================
print('\n' + '=' * 74)
print('  2. OHLCV AUDIT')
print('=' * 74)

for sym in ['BTC', 'ETH', 'HYPE', 'ZEC']:
    print(f"\n  --- {sym} ---")
    df = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", conn)
    if df.empty:
        print(f"    EMPTY!")
        continue
    
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.set_index('ts').sort_index()
    
    # Basic stats
    print(f"    Rows: {len(df)}")
    print(f"    Range: {df.index[0]} → {df.index[-1]}")
    
    # Duplicates
    dups = df.index.duplicated().sum()
    print(f"    Duplicates: {dups}")
    
    # Gaps (should be 1H frequency)
    diffs = df.index.to_series().diff().dropna()
    expected = pd.Timedelta(hours=1)
    gaps = diffs[diffs != expected]
    if len(gaps) > 0:
        # Group consecutive gaps
        gap_sizes = gaps.value_counts().head(10)
        print(f"    Gaps (≠1H): {len(gaps)} occurrences")
        for td, cnt in gap_sizes.items():
            hours = td.total_seconds() / 3600
            print(f"      {hours:.0f}h gap: {cnt} times")
        # Total missing hours
        total_missing = sum((gaps - expected).dt.total_seconds().sum() for _ in [0]) 
        # Better: calculate expected vs actual
        total_period = (df.index[-1] - df.index[0]).total_seconds() / 3600
        expected_rows = int(total_period) + 1
        missing = expected_rows - len(df)
        print(f"    Expected rows: {expected_rows}, Actual: {len(df)}, Missing: {missing} ({missing/expected_rows*100:.1f}%)")
    else:
        print(f"    Gaps: 0 (perfect 1H continuity)")
    
    # Anomalies
    # 2a. OHLC consistency: high >= max(open,close), low <= min(open,close)
    bad_h = (df['high'] < df[['open', 'close']].max(axis=1)).sum()
    bad_l = (df['low'] > df[['open', 'close']].min(axis=1)).sum()
    print(f"    OHLC violations: high<max(o,c)={bad_h}, low>min(o,c)={bad_l}")
    
    # 2b. Zero/negative values
    for col in ['open', 'high', 'low', 'close', 'volume']:
        zeros = (df[col] <= 0).sum()
        if zeros > 0:
            print(f"    {col} <= 0: {zeros} rows")
    
    # 2c. Volume check (spot vs futures detection)
    # Split by year and check volume magnitude
    df['year'] = df.index.year
    vol_by_year = df.groupby('year')['volume'].mean()
    print(f"    Volume by year (avg):")
    for yr, v in vol_by_year.items():
        print(f"      {yr}: {v:,.0f}")
    
    # 2d. Price check - look for sudden jumps
    ret = df['close'].pct_change()
    max_jump = ret.abs().max()
    max_jump_ts = ret.abs().idxmax()
    print(f"    Max price jump: {max_jump*100:.1f}% at {max_jump_ts}")
    
    # 2e. Check if data switches from spot to futures at some point
    # Spot volume is typically much lower
    if len(vol_by_year) > 1:
        vol_ratio = vol_by_year.max() / vol_by_year.min()
        if vol_ratio > 5:
            print(f"    ⚠️ Volume ratio max/min = {vol_ratio:.1f}x — possible spot/futures mix!")

# ============================================================
# 3. OI AUDIT
# ============================================================
print('\n' + '=' * 74)
print('  3. OI AUDIT')
print('=' * 74)

for sym in ['BTC', 'ETH', 'HYPE', 'ZEC']:
    print(f"\n  --- {sym} ---")
    df = pd.read_sql(f"SELECT ts, oi_value FROM open_interest WHERE symbol='{sym}' ORDER BY ts", conn)
    if df.empty:
        print(f"    EMPTY!")
        continue
    
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.set_index('ts').sort_index()
    
    print(f"    Rows: {len(df)}")
    print(f"    Range: {df.index[0]} → {df.index[-1]}")
    
    # Duplicates
    dups = df.index.duplicated().sum()
    print(f"    Duplicates: {dups}")
    
    # Gaps
    diffs = df.index.to_series().diff().dropna()
    expected = pd.Timedelta(hours=1)
    gaps = diffs[diffs != expected]
    if len(gaps) > 0:
        total_period = (df.index[-1] - df.index[0]).total_seconds() / 3600
        expected_rows = int(total_period) + 1
        missing = expected_rows - len(df)
        print(f"    Gaps: {len(gaps)} occurrences, missing ~{missing} rows ({missing/expected_rows*100:.1f}%)")
    else:
        print(f"    Gaps: 0 (perfect 1H continuity)")
    
    # Zero/negative OI
    zeros = (df['oi_value'] <= 0).sum()
    print(f"    oi_value <= 0: {zeros}")
    
    # Stats
    print(f"    OI range: {df['oi_value'].min():,.0f} → {df['oi_value'].max():,.0f}")
    print(f"    OI mean: {df['oi_value'].mean():,.0f}")
    
    # Sudden jumps
    ret = df['oi_value'].pct_change()
    max_jump = ret.abs().max()
    max_jump_ts = ret.abs().idxmax()
    print(f"    Max OI jump: {max_jump*100:.1f}% at {max_jump_ts}")
    
    # Check for flat (stagnant) periods
    df['year'] = df.index.year
    for yr in sorted(df['year'].unique()):
        sub = df[df['year'] == yr]
        if len(sub) > 10:
            std = sub['oi_value'].std()
            mean = sub['oi_value'].mean()
            cv = std / mean if mean > 0 else 0
            if cv < 0.01:
                print(f"    ⚠️ {yr}: OI nearly flat (CV={cv:.4f}), possible data stagnation")

# ============================================================
# 4. ALIGNMENT: OHLCV vs OI
# ============================================================
print('\n' + '=' * 74)
print('  4. OHLCV vs OI ALIGNMENT')
print('=' * 74)

for sym in ['BTC', 'ETH', 'HYPE', 'ZEC']:
    oh = pd.read_sql(f"SELECT ts FROM ohlcv_1h WHERE symbol='{sym}'", conn)
    oi = pd.read_sql(f"SELECT ts FROM open_interest WHERE symbol='{sym}'", conn)
    
    if oh.empty or oi.empty:
        print(f"  {sym}: missing one or both tables")
        continue
    
    oh_set = set(pd.to_datetime(oh['ts'], format='mixed', utc=True))
    oi_set = set(pd.to_datetime(oi['ts'], format='mixed', utc=True))
    
    overlap = oh_set & oi_set
    oh_only = oh_set - oi_set
    oi_only = oi_set - oh_set
    
    print(f"  {sym}:")
    print(f"    OHLCV: {len(oh_set)}, OI: {len(oi_set)}, Overlap: {len(overlap)}")
    print(f"    OHLCV-only: {len(oh_only)}, OI-only: {len(oi_only)}")
    if overlap:
        overlap_sorted = sorted(overlap)
        print(f"    Overlap range: {overlap_sorted[0]} → {overlap_sorted[-1]}")
        days = (overlap_sorted[-1] - overlap_sorted[0]).days
        print(f"    Overlap days: {days} ({days/365.25:.1f} years)")

# ============================================================
# 5. SPOT vs FUTURES DETECTION
# ============================================================
print('\n' + '=' * 74)
print('  5. SPOT vs FUTURES DETECTION')
print('=' * 74)

for sym in ['BTC', 'ETH', 'ZEC']:
    print(f"\n  --- {sym} ---")
    df = pd.read_sql(f"SELECT ts, volume FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", conn)
    if df.empty:
        continue
    
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.set_index('ts').sort_index()
    df['year_month'] = df.index.to_period('M').astype(str)
    
    # Check volume transition
    monthly_vol = df.groupby('year_month')['volume'].mean()
    
    # Find where volume changes dramatically
    if len(monthly_vol) > 2:
        vol_shifts = monthly_vol.pct_change()
        big_shifts = vol_shifts[vol_shifts.abs() > 2.0]  # >200% change
        if len(big_shifts) > 0:
            print(f"    Large volume shifts (>200% MoM):")
            for ts, shift in big_shifts.items():
                print(f"      {ts}: {shift*100:+.0f}% (vol={monthly_vol[ts]:,.0f})")
        
        # Check if there's a clear regime change
        early = monthly_vol.head(6).mean()
        late = monthly_vol.tail(6).mean()
        if early > 0 and late > 0:
            ratio = late / early
            if ratio > 5:
                print(f"    ⚠️ Early avg vol={early:,.0f} vs Late avg vol={late:,.0f} (ratio={ratio:.1f}x)")
                print(f"    Possible SPOT→FUTURES transition!")
            elif ratio < 0.2:
                print(f"    ⚠️ Early avg vol={early:,.0f} vs Late avg vol={late:,.0f} (ratio={ratio:.1f}x)")
                print(f"    Possible FUTURES→SPOT transition!")
            else:
                print(f"    Volume stable: early={early:,.0f} late={late:,.0f} (ratio={ratio:.1f}x)")

# ============================================================
# 6. SUMMARY
# ============================================================
print('\n' + '=' * 74)
print('  6. SUMMARY')
print('=' * 74)

print("\n  Data coverage:")
for sym in ['BTC', 'ETH', 'HYPE', 'ZEC']:
    oh = pd.read_sql(f"SELECT MIN(ts), MAX(ts), COUNT(*) FROM ohlcv_1h WHERE symbol='{sym}'", conn).fetchone()
    oi = pd.read_sql(f"SELECT MIN(ts), MAX(ts), COUNT(*) FROM open_interest WHERE symbol='{sym}'", conn).fetchone()
    print(f"    {sym}: OHLCV {oh[2]} rows ({oh[0]} → {oh[1]})")
    print(f"    {sym}: OI     {oi[2]} rows ({oi[0]} → {oi[1]})")

conn.close()
print('\n  AUDIT COMPLETE.')
