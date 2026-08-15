#!/usr/bin/env python3
"""
Verify BTC kline data source: spot or futures?
1. Compare DB prices with Binance Futures API (live)
2. Compare DB prices with Binance Spot API (live)
3. Check if DB has futures-specific volume patterns
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3
import pandas as pd
import requests

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)

print("=" * 85)
print("  BTC K-line Data Source Verification: Spot or Futures?")
print("=" * 85)

# ============================================================
# 1. Get recent BTC prices from DB
# ============================================================
print("\n=== 1. Recent BTC 1H bars from DB ===")
db_bars = pd.read_sql("""
    SELECT ts, open, high, low, close, volume 
    FROM ohlcv_1h 
    WHERE symbol='BTC' 
    ORDER BY ts DESC 
    LIMIT 24
""", conn)
print(db_bars.to_string(index=False))
conn.close()

# Get the most recent bar timestamp
last_ts = db_bars['ts'].iloc[0]
print(f"\n  Last DB bar: {last_ts}")
print(f"  Last DB close: ${db_bars['close'].iloc[0]:,.2f}")
print(f"  Last DB volume: {db_bars['volume'].iloc[0]:,.2f}")

# ============================================================
# 2. Fetch from Binance Futures API
# ============================================================
print("\n=== 2. Binance Futures API (fapi.binance.com) ===")
try:
    url = "https://fapi.binance.com/fapi/v1/klines"
    params = {"symbol": "BTCUSDT", "interval": "1h", "limit": 24}
    resp = requests.get(url, params=params, timeout=10)
    futures_data = resp.json()
    
    print(f"  HTTP status: {resp.status_code}")
    print(f"  Bars returned: {len(futures_data)}")
    
    # Compare last 5 bars
    print(f"\n  {'Open time':>20} {'Open':>12} {'High':>12} {'Low':>12} {'Close':>12} {'Volume':>15}")
    for bar in futures_data[-5:]:
        import datetime
        ts = datetime.datetime.fromtimestamp(bar[0]/1000, tz=datetime.timezone.utc)
        print(f"  {ts.strftime('%Y-%m-%d %H:%M'):>20} {float(bar[1]):>12,.2f} {float(bar[2]):>12,.2f} {float(bar[3]):>12,.2f} {float(bar[4]):>12,.2f} {float(bar[5]):>15,.2f}")
    
    futures_last_close = float(futures_data[-1][4])
    futures_last_vol = float(futures_data[-1][5])
    print(f"\n  Futures last close: ${futures_last_close:,.2f}")
    print(f"  Futures last volume: {futures_last_vol:,.2f}")
    
except Exception as e:
    print(f"  ERROR: {e}")
    futures_last_close = None
    futures_last_vol = None

# ============================================================
# 3. Fetch from Binance Spot API
# ============================================================
print("\n=== 3. Binance Spot API (api.binance.com) ===")
try:
    url = "https://api.binance.com/api/v3/klines"
    params = {"symbol": "BTCUSDT", "interval": "1h", "limit": 24}
    resp = requests.get(url, params=params, timeout=10)
    spot_data = resp.json()
    
    print(f"  HTTP status: {resp.status_code}")
    print(f"  Bars returned: {len(spot_data)}")
    
    # Compare last 5 bars
    print(f"\n  {'Open time':>20} {'Open':>12} {'High':>12} {'Low':>12} {'Close':>12} {'Volume':>15}")
    for bar in spot_data[-5:]:
        import datetime
        ts = datetime.datetime.fromtimestamp(bar[0]/1000, tz=datetime.timezone.utc)
        print(f"  {ts.strftime('%Y-%m-%d %H:%M'):>20} {float(bar[1]):>12,.2f} {float(bar[2]):>12,.2f} {float(bar[3]):>12,.2f} {float(bar[4]):>12,.2f} {float(bar[5]):>15,.2f}")
    
    spot_last_close = float(spot_data[-1][4])
    spot_last_vol = float(spot_data[-1][5])
    print(f"\n  Spot last close: ${spot_last_close:,.2f}")
    print(f"  Spot last volume: {spot_last_vol:,.2f}")
    
except Exception as e:
    print(f"  ERROR: {e}")
    spot_last_close = None
    spot_last_vol = None

# ============================================================
# 4. Direct comparison
# ============================================================
print("\n=== 4. Direct Comparison ===")
db_close = db_bars['close'].iloc[0]
db_vol = db_bars['volume'].iloc[0]

print(f"  DB      last close: ${db_close:,.2f}  volume: {db_vol:,.2f}")
if futures_last_close:
    diff_f = abs(db_close - futures_last_close) / futures_last_close * 100
    print(f"  Futures last close: ${futures_last_close:,.2f}  volume: {futures_last_vol:,.2f}")
    print(f"  DB vs Futures price diff: {diff_f:.4f}%")
    vol_diff_f = abs(db_vol - futures_last_vol) / futures_last_vol * 100 if futures_last_vol > 0 else 999
    print(f"  DB vs Futures volume diff: {vol_diff_f:.2f}%")
if spot_last_close:
    diff_s = abs(db_close - spot_last_close) / spot_last_close * 100
    print(f"  Spot    last close: ${spot_last_close:,.2f}  volume: {spot_last_vol:,.2f}")
    print(f"  DB vs Spot price diff: {diff_s:.4f}%")
    vol_diff_s = abs(db_vol - spot_last_vol) / spot_last_vol * 100 if spot_last_vol > 0 else 999
    print(f"  DB vs Spot volume diff: {vol_diff_s:.2f}%")

# ============================================================
# 5. Check historical volume patterns (spot vs futures)
# ============================================================
print("\n=== 5. Historical Volume Check (futures vs spot signature) ===")
conn = sqlite3.connect(DB)
# In 2021, futures volume should be much higher than spot volume
# If our DB has low volume in 2021, it's likely spot data
hist = pd.read_sql("""
    SELECT 
        substr(ts, 1, 7) as month,
        AVG(volume) as avg_vol,
        AVG(close) as avg_close,
        COUNT(*) as n
    FROM ohlcv_1h 
    WHERE symbol='BTC' AND ts >= '2021-01-01' AND ts < '2025-01-01'
    GROUP BY substr(ts, 1, 7)
    ORDER BY month
""", conn)
conn.close()

print(f"\n  {'Month':<8} {'Avg Volume':>15} {'Avg Close':>12} {'Volume/Price':>15}")
print("  " + "-" * 55)
for _, row in hist.iterrows():
    ratio = row['avg_vol'] / row['avg_close'] if row['avg_close'] > 0 else 0
    print(f"  {row['month']:<8} {row['avg_vol']:>15,.0f} {row['avg_close']:>12,.2f} {ratio:>15,.2f}")

# Spot volume is typically in BTC (actual coins traded)
# Futures volume is in USDT (notional value)
# If volume/price ratio is ~1, it's spot (BTC volume)
# If volume/price >> 1, it's futures (USDT notional)

print(f"\n{'='*85}")
print("  CONCLUSION:")
print("  - If DB volume ~ Futures volume => FUTURES data")
print("  - If DB volume ~ Spot volume => SPOT data")
print("  - Spot volume is in BTC, Futures volume is in USDT")
print("  - If volume/price ratio is small (~1-10x), likely spot")
print("  - If volume/price ratio is large (100-1000x), likely futures (USDT)")
print(f"{'='*85}")
