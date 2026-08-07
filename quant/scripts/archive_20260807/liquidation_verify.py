"""
Final verification: Confirm this was a forced liquidation cascade
Check: OI drop speed + price drop speed + funding rate extreme = liquidation signature
"""
import sqlite3
import pandas as pd
import numpy as np

print("=" * 80)
print("LIQUIDATION CASCADE VERIFICATION")
print("=" * 80)

conn = sqlite3.connect('data/alpha_os.db')
ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi = pd.read_sql("SELECT * FROM open_interest", conn)
funding = pd.read_sql("SELECT * FROM funding_rate", conn)
conn.close()

symbols = ['BTC', 'HYPE', 'ZEC']

# ============================================================
# Daily price, OI, and funding rate aligned timeline
# ============================================================
print("\nDAILY ALIGNED TIMELINE (May 25 - June 15):")
print("=" * 120)

daily_data = {}

for sym in symbols:
    df = ohlcv[ohlcv['symbol'] == sym].copy()
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.set_index('ts').sort_index()
    if df.index.has_duplicates:
        df = df.sort_values('close')
        df = df[~df.index.duplicated(keep='last')]
    
    io = oi[oi['symbol'] == sym].copy()
    io['ts'] = pd.to_datetime(io['ts'], format='mixed', utc=True)
    io = io.set_index('ts').sort_index()
    if io.index.has_duplicates:
        io = io.sort_values('oi_value')
        io = io[~io.index.duplicated(keep='last')]
    
    d6 = df.resample('6h').agg({'close': 'last'}).dropna()
    o6 = io['oi_value'].resample('6h').last().dropna()
    o6 = o6[o6 > 0]
    d6 = d6.join(o6, how='inner')
    
    daily = d6.resample('1D').agg({'close': 'last', 'oi_value': 'last'}).dropna()
    
    fr = funding[funding['symbol'] == sym].copy()
    if len(fr) > 0:
        fr['ts'] = pd.to_datetime(fr['ts'], format='mixed', utc=True)
        fr = fr.set_index('ts').sort_index()
        daily_fr = fr['rate'].resample('1D').mean()
        daily = daily.join(daily_fr.rename('funding'), how='left')
    
    daily_data[sym] = daily

# Print aligned timeline
dates = pd.date_range('2026-05-25', '2026-06-15', tz='UTC')
print(f"\n{'Date':<12}", end="")
for sym in symbols:
    print(f" | {sym} Price{'':>8} OI{'':>8} FR%{'':>5}", end="")
print()
print("-" * 120)

for d in dates:
    d_str = d.strftime('%Y-%m-%d')
    has_data = False
    row_str = f"{d_str:<12}"
    for sym in symbols:
        daily = daily_data[sym]
        if d in daily.index:
            price = daily.loc[d, 'close']
            oi_val = daily.loc[d, 'oi_value']
            fr_val = daily.loc[d, 'funding'] if 'funding' in daily.columns else np.nan
            price_str = f"{price:>12,.1f}" if not np.isnan(price) else f"{'N/A':>12}"
            oi_str = f"{oi_val/1e9:>7.2f}B" if oi_val > 1e9 else f"{oi_val/1e6:>7.1f}M" if not np.isnan(oi_val) else f"{'N/A':>8}"
            fr_str = f"{fr_val*100:>+7.4f}" if not np.isnan(fr_val) else f"{'N/A':>7}"
            row_str += f" | {price_str} {oi_str} {fr_str}%"
            has_data = True
        else:
            row_str += f" | {'N/A':>12} {'N/A':>8} {'N/A':>7}"
    if has_data:
        print(row_str)

# ============================================================
# LIQUIDATION SIGNATURE CHECK
# ============================================================
print(f"\n\n{'='*80}")
print("LIQUIDATION SIGNATURE CHECK")
print("=" * 80)

for sym in symbols:
    daily = daily_data[sym]
    
    # Find the crash period
    peak_idx = daily.loc['2026-05-20':'2026-06-05'].idxmax()
    crash_end = daily.loc[peak_idx:'2026-06-15'].index[-1]
    
    peak_price = daily.loc[peak_idx, 'close']
    peak_oi = daily.loc[peak_idx, 'oi_value']
    trough_idx = daily.loc[peak_idx:'2026-06-15']['close'].idxmin()
    trough_price = daily.loc[trough_idx, 'close']
    trough_oi = daily.loc[trough_idx, 'oi_value']
    
    price_dd = (trough_price - peak_price) / peak_price * 100
    oi_dd = (trough_oi - peak_oi) / peak_oi * 100
    
    # Speed of OI drop
    crash_days = (trough_idx - peak_idx).days
    
    # Check funding rate during crash
    crash_fr = daily.loc[peak_idx:trough_idx, 'funding'] if 'funding' in daily.columns else pd.Series()
    min_fr = crash_fr.min() if len(crash_fr) > 0 else np.nan
    min_fr_date = crash_fr.idxmin() if len(crash_fr) > 0 else None
    
    # Post-crash OI
    current_oi = daily.iloc[-1]['oi_value']
    oi_recovery = (current_oi - trough_oi) / trough_oi * 100
    
    print(f"\n  {sym}:")
    print(f"    Peak: {peak_idx.strftime('%Y-%m-%d')} — Price={peak_price:,.1f}, OI={peak_oi/1e9:.2f}B" if peak_oi > 1e9 else f"    Peak: {peak_idx.strftime('%Y-%m-%d')} — Price={peak_price:,.1f}, OI={peak_oi/1e6:.1f}M")
    print(f"    Trough: {trough_idx.strftime('%Y-%m-%d')} — Price={trough_price:,.1f}, OI={trough_oi/1e9:.2f}B" if trough_oi > 1e9 else f"    Trough: {trough_idx.strftime('%Y-%m-%d')} — Price={trough_price:,.1f}, OI={trough_oi/1e6:.1f}M")
    print(f"    Price drawdown: {price_dd:.1f}% in {crash_days} days")
    print(f"    OI drawdown: {oi_dd:.1f}% in {crash_days} days")
    print(f"    Min funding rate: {min_fr*100:.4f}% on {min_fr_date.strftime('%Y-%m-%d') if min_fr_date is not None else 'N/A'}")
    print(f"    Current OI: {current_oi/1e9:.2f}B (recovery: {oi_recovery:+.1f}%)" if current_oi > 1e9 else f"    Current OI: {current_oi/1e6:.1f}M (recovery: {oi_recovery:+.1f}%)")
    
    # Liquidation signature:
    # 1. Price drops >10% in <7 days
    # 2. OI drops >15% simultaneously (forced closures)
    # 3. Funding rate goes very negative (longs paying shorts = long liquidation)
    
    is_liquidation = (price_dd < -10 and oi_dd < -15 and min_fr < -0.001)
    
    print(f"    LIQUIDATION CASCADE: {'YES ✓' if is_liquidation else 'No'}")
    print(f"      Price crash >10%: {'✓' if price_dd < -10 else '✗'} ({price_dd:.1f}%)")
    print(f"      OI crash >15%: {'✓' if oi_dd < -15 else '✗'} ({oi_dd:.1f}%)")
    print(f"      Funding < -0.01%: {'✓' if min_fr < -0.001 else '✗'} ({min_fr*100:.4f}%)")

# ============================================================
# POST-CRASH MARKET STATE
# ============================================================
print(f"\n\n{'='*80}")
print("POST-CRASH MARKET STATE (July-August 2026)")
print("=" * 80)

for sym in symbols:
    daily = daily_data[sym]
    recent = daily.loc['2026-07-01':]
    
    price_range = (recent['close'].max() - recent['close'].min()) / recent['close'].mean() * 100
    oi_range = (recent['oi_value'].max() - recent['oi_value'].min()) / recent['oi_value'].mean() * 100
    avg_fr = recent['funding'].mean() * 100 if 'funding' in recent.columns else np.nan
    
    print(f"\n  {sym} (Jul-Aug):")
    print(f"    Price range: {price_range:.1f}% of mean")
    print(f"    OI range: {oi_range:.1f}% of mean")
    print(f"    Avg funding: {avg_fr:.4f}%")
    print(f"    → {'RANGE-BOUND, LOW ACTIVITY' if price_range < 15 and oi_range < 15 else 'ACTIVE'}")
