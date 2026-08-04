#!/usr/bin/env python3
"""Verify which DB has correct data by checking Binance API directly."""
import requests
import sqlite3
from datetime import datetime, timezone

# 2026-06-22 08:00 UTC = timestamp
# Let me check a few bars that differ between old and new DB

# ZEC 2026-06-22 08:00 UTC
# old: open=434.43  high=442.95  low=433.9   close=441.71  vol=23388
# new: open=451.18  high=453.96  low=449.64  close=452.51  vol=34579

# Convert 2026-06-22 08:00 UTC to timestamp
dt = datetime(2026, 6, 22, 8, 0, 0, tzinfo=timezone.utc)
ts_ms = int(dt.timestamp() * 1000)
print(f"Checking ZEC 2026-06-22 08:00 UTC = {ts_ms}")

# Query Binance Futures API
url = f"https://fapi.binance.com/fapi/v1/klines?symbol=ZECUSDT&interval=1h&startTime={ts_ms}&endTime={ts_ms+3600000}&limit=1"
try:
    resp = requests.get(url, timeout=15)
    data = resp.json()
    if isinstance(data, list) and len(data) > 0:
        k = data[0]
        # [openTime, open, high, low, close, volume, closeTime, ...]
        print(f"\nBinance API result:")
        print(f"  Open:  {float(k[1]):.2f}")
        print(f"  High:  {float(k[2]):.2f}")
        print(f"  Low:   {float(k[3]):.2f}")
        print(f"  Close: {float(k[4]):.2f}")
        print(f"  Vol:   {float(k[5]):.2f}")
        
        print(f"\nOld DB:")
        print(f"  Open:  434.43")
        print(f"  High:  442.95")
        print(f"  Low:   433.90")
        print(f"  Close: 441.71")
        print(f"  Vol:   23388.05")
        
        print(f"\nNew DB:")
        print(f"  Open:  451.18")
        print(f"  High:  453.96")
        print(f"  Low:   449.64")
        print(f"  Close: 452.51")
        print(f"  Vol:   34579.90")
        
        api_open = float(k[1])
        old_open = 434.43
        new_open = 451.18
        
        print(f"\n=== VERDICT ===")
        print(f"  API  open: {api_open:.2f}")
        print(f"  Old  diff: {abs(api_open - old_open):.2f} ({'MATCH' if abs(api_open - old_open) < 0.5 else 'MISMATCH'})")
        print(f"  New  diff: {abs(api_open - new_open):.2f} ({'MATCH' if abs(api_open - new_open) < 0.5 else 'MISMATCH'})")
    else:
        print(f"  API returned: {data}")
except Exception as e:
    print(f"  Error: {e}")

# Also check BTC
print("\n" + "=" * 60)
dt2 = datetime(2026, 6, 22, 8, 0, 0, tzinfo=timezone.utc)
ts_ms2 = int(dt2.timestamp() * 1000)
url2 = f"https://fapi.binance.com/fapi/v1/klines?symbol=BTCUSDT&interval=1h&startTime={ts_ms2}&endTime={ts_ms2+3600000}&limit=1"
try:
    resp2 = requests.get(url2, timeout=15)
    data2 = resp2.json()
    if isinstance(data2, list) and len(data2) > 0:
        k2 = data2[0]
        print(f"\nBTC 2026-06-22 08:00 UTC")
        print(f"\nBinance API:")
        print(f"  Open:  {float(k2[1]):.1f}")
        print(f"  High:  {float(k2[2]):.1f}")
        print(f"  Low:   {float(k2[3]):.1f}")
        print(f"  Close: {float(k2[4]):.1f}")
        print(f"  Vol:   {float(k2[5]):.1f}")
        
        print(f"\nOld DB:")
        print(f"  Open:  64179.3  High: 64320.0  Low: 64005.6  Close: 64132.4  Vol: 2241.7")
        print(f"\nNew DB:")
        print(f"  Open:  64188.0  High: 64332.4  Low: 64014.9  Close: 64133.8  Vol: 3083.1")
        
        api_open = float(k2[1])
        old_open = 64179.3
        new_open = 64188.0
        
        print(f"\n=== VERDICT ===")
        print(f"  API  open: {api_open:.1f}")
        print(f"  Old  diff: {abs(api_open - old_open):.1f} ({'MATCH' if abs(api_open - old_open) < 5 else 'MISMATCH'})")
        print(f"  New  diff: {abs(api_open - new_open):.1f} ({'MATCH' if abs(api_open - new_open) < 5 else 'MISMATCH'})")
except Exception as e:
    print(f"  Error: {e}")

# Check HYPE too
print("\n" + "=" * 60)
url3 = f"https://fapi.binance.com/fapi/v1/klines?symbol=HYPEUSDT&interval=1h&startTime={ts_ms}&endTime={ts_ms+3600000}&limit=1"
try:
    resp3 = requests.get(url3, timeout=15)
    data3 = resp3.json()
    if isinstance(data3, list) and len(data3) > 0:
        k3 = data3[0]
        print(f"\nHYPE 2026-06-22 08:00 UTC")
        print(f"\nBinance API:")
        print(f"  Open:  {float(k3[1]):.3f}")
        print(f"  High:  {float(k3[2]):.3f}")
        print(f"  Low:   {float(k3[3]):.3f}")
        print(f"  Close: {float(k3[4]):.3f}")
        print(f"  Vol:   {float(k3[5]):.1f}")
        
        print(f"\nOld DB:")
        print(f"  Open:  66.93  High: 67.72  Low: 66.86  Close: 67.62  Vol: 214777.5")
        print(f"\nNew DB:")
        print(f"  Open:  67.288  High: 67.949  Low: 67.069  Close: 67.436  Vol: 675279.9")
        
        api_open = float(k3[1])
        old_open = 66.93
        new_open = 67.288
        
        print(f"\n=== VERDICT ===")
        print(f"  API  open: {api_open:.3f}")
        print(f"  Old  diff: {abs(api_open - old_open):.3f} ({'MATCH' if abs(api_open - old_open) < 0.05 else 'MISMATCH'})")
        print(f"  New  diff: {abs(api_open - new_open):.3f} ({'MATCH' if abs(api_open - new_open) < 0.05 else 'MISMATCH'})")
except Exception as e:
    print(f"  Error: {e}")
