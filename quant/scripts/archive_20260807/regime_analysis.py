"""
Market regime analysis: Did volatility and OI activity actually decline?
Check if the factor decay correlates with a market regime shift.
"""
import sqlite3
import pandas as pd
import numpy as np

print("=" * 80)
print("MARKET REGIME ANALYSIS: Volatility & OI Activity (2025-06 ~ 2026-08)")
print("=" * 80)

conn = sqlite3.connect('data/alpha_os.db')
ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

symbols = ['BTC', 'HYPE', 'ZEC']

for sym in symbols:
    df = ohlcv[ohlcv['symbol'] == sym].copy()
    io = oi[oi['symbol'] == sym].copy()

    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.set_index('ts').sort_index()
    io['ts'] = pd.to_datetime(io['ts'], format='mixed', utc=True)
    io = io.set_index('ts').sort_index()

    if df.index.has_duplicates:
        df = df.sort_values('close')
        df = df[~df.index.duplicated(keep='last')]
    if io.index.has_duplicates:
        io = io.sort_values('oi_value')
        io = io[~io.index.duplicated(keep='last')]

    # Resample to 6H
    d6 = df.resample('6h').agg({'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'}).dropna()
    o6 = io['oi_value'].resample('6h').last().dropna()
    o6 = o6[o6 > 0]
    d6 = d6.join(o6.rename('oiv'), how='inner').dropna(subset=['oiv'])

    # Compute metrics
    d6['chg'] = d6['oiv'].pct_change()          # OI change rate
    d6['ret'] = d6['close'].pct_change()         # Price return
    d6['vol_6h'] = d6['ret'].rolling(24).std()   # 24-bar (6 day) rolling vol
    d6['abs_chg'] = d6['chg'].abs()              # Absolute OI change (activity)
    d6['abs_ret'] = d6['ret'].abs()              # Absolute price move
    d6['range_pct'] = (d6['high'] - d6['low']) / d6['close']  # Intra-bar range %
    d6['month'] = d6.index.to_period('M').astype(str)

    # Monthly stats
    monthly = d6.groupby('month').agg(
        avg_oi_chg_abs=('abs_chg', 'mean'),
        avg_oi_chg_std=('chg', 'std'),
        avg_price_vol=('vol_6h', 'mean'),
        avg_abs_ret=('abs_ret', 'mean'),
        avg_range=('range_pct', 'mean'),
        avg_oi_level=('oiv', 'mean'),
        oi_chg_range=('chg', lambda x: x.max() - x.min()),
    ).round(6)

    # Filter to recent months
    recent = monthly.loc['2026-01':'2026-08']
    
    print(f"\n{'='*80}")
    print(f"  {sym}")
    print(f"{'='*80}")
    print(f"\n{'Month':<10} {'|OI Chg|':>10} {'OI Std':>10} {'Price Vol':>11} {'|Ret|':>9} {'Range%':>9} {'OI Level':>14} {'Chg Range':>10}")
    print("-" * 85)
    
    for m, row in recent.iterrows():
        marker = ""
        if m == '2026-06':
            marker = " ← decay start"
        elif m == '2026-07':
            marker = " ← deploy"
        elif m == '2026-08':
            marker = " ← now"
        print(f"{m:<10} {row['avg_oi_chg_abs']*100:>9.3f}% {row['avg_oi_chg_std']*100:>9.3f}% {row['avg_price_vol']*100:>10.4f}% {row['avg_abs_ret']*100:>8.3f}% {row['avg_range']*100:>8.3f}% {row['avg_oi_level']:>14,.0f} {row['oi_chg_range']*100:>9.3f}%{marker}")

    # Also compute ratio: recent months vs peak months
    print(f"\n  Comparison (June-Aug 2026 vs March-May 2026):")
    peak = monthly.loc['2026-03':'2026-05']
    decay = monthly.loc['2026-06':'2026-08']
    
    for col in ['avg_oi_chg_abs', 'avg_oi_chg_std', 'avg_price_vol', 'avg_abs_ret', 'avg_range', 'oi_chg_range']:
        peak_val = peak[col].mean()
        decay_val = decay[col].mean()
        ratio = decay_val / peak_val if peak_val > 0 else 0
        print(f"    {col:<20}: peak={peak_val*100:.4f}%  decay={decay_val*100:.4f}%  ratio={ratio:.2f}x")

# ============================================================
# Also check: is the factor signal less frequent now?
# ============================================================
print(f"\n\n{'='*80}")
print("SIGNAL FREQUENCY: How often does the factor trigger?")
print("=" * 80)

from quant.trading.signal_builder import build_signal

for sym in symbols:
    df_s = ohlcv[ohlcv['symbol'] == sym].copy()
    io_s = oi[oi['symbol'] == sym].copy()
    
    result = build_signal(sym, df_s, io_s, lookback=24, threshold=20)
    if result is None:
        continue
    
    result['month'] = result.index.to_period('M').astype(str)
    
    # Count signals per month
    monthly_sig = result.groupby('month').agg(
        total_bars=('signal', 'count'),
        long_signals=('signal', lambda x: (x == 1).sum()),
        short_signals=('signal', lambda x: (x == -1).sum()),
        flat_bars=('signal', lambda x: (x == 0).sum()),
    )
    monthly_sig['signal_rate'] = (monthly_sig['long_signals'] + monthly_sig['short_signals']) / monthly_sig['total_bars']
    
    recent = monthly_sig.loc['2026-01':'2026-08']
    print(f"\n  {sym}:")
    print(f"  {'Month':<10} {'Bars':>6} {'LONG':>6} {'SHORT':>6} {'FLAT':>6} {'SigRate':>9}")
    print(f"  {'-'*45}")
    for m, row in recent.iterrows():
        marker = ""
        if m == '2026-06': marker = " ←"
        elif m == '2026-07': marker = " ←"
        elif m == '2026-08': marker = " ←"
        print(f"  {m:<10} {int(row['total_bars']):>6} {int(row['long_signals']):>6} {int(row['short_signals']):>6} {int(row['flat_bars']):>6} {row['signal_rate']*100:>8.1f}%{marker}")
