"""Test downloading Futures OI (Open Interest) snapshot from Binance Vision."""
import requests
import zipfile
import io
import csv

# Binance Vision provides OI snapshot history
# URL pattern: https://data.binance.vision/data/futures/um/daily/openInterestHist/{SYMBOL}/{SYMBOL}-openInterest-{DATE}.zip
# Or: https://data.binance.vision/data/futures/um/monthly/openInterestHist/{SYMBOL}/{SYMBOL}-openInterest-{YEAR}-{MONTH}.zip

BASE = "https://data.binance.vision/data/futures/um"

# Test 1: Daily OI snapshot
print("=== Test 1: Daily OI snapshot (ETHUSDT 2025-06-01) ===")
url = f"{BASE}/daily/openInterestHist/ETHUSDT/ETHUSDT-openInterest-2025-06-01.zip"
try:
    r = requests.get(url, timeout=15)
    print(f"Status: {r.status_code}, Size: {len(r.content)} bytes")
    if r.status_code == 200:
        z = zipfile.ZipFile(io.BytesIO(r.content))
        for name in z.namelist():
            print(f"  File: {name}")
            content = z.read(name).decode('utf-8')
            lines = content.strip().split('\n')
            print(f"  Total {len(lines)} rows")
            for line in lines[:5]:
                print(f"    {line}")
    else:
        print(f"  Body: {r.text[:300]}")
except Exception as e:
    print(f"  FAIL: {e}")

# Test 2: Monthly OI snapshot
print("\n=== Test 2: Monthly OI snapshot (ETHUSDT 2025-06) ===")
url2 = f"{BASE}/monthly/openInterestHist/ETHUSDT/ETHUSDT-openInterest-2025-06.zip"
try:
    r = requests.get(url2, timeout=15)
    print(f"Status: {r.status_code}, Size: {len(r.content)} bytes")
    if r.status_code == 200:
        z = zipfile.ZipFile(io.BytesIO(r.content))
        for name in z.namelist():
            print(f"  File: {name}")
            content = z.read(name).decode('utf-8')
            lines = content.strip().split('\n')
            print(f"  Total {len(lines)} rows")
            for line in lines[:5]:
                print(f"    {line}")
            print(f"  Last: {lines[-1]}")
    else:
        print(f"  Body: {r.text[:300]}")
except Exception as e:
    print(f"  FAIL: {e}")

# Test 3: Try metrics endpoint
print("\n=== Test 3: Try metrics openInterestHist ===")
url3 = f"{BASE}/daily/metrics/ETHUSDT/ETHUSDT-metrics-2025-06-01.zip"
try:
    r = requests.get(url3, timeout=15)
    print(f"Status: {r.status_code}")
    if r.status_code == 200:
        z = zipfile.ZipFile(io.BytesIO(r.content))
        for name in z.namelist():
            content = z.read(name).decode('utf-8')
            lines = content.strip().split('\n')
            for line in lines[:5]:
                print(f"    {line}")
    else:
        print(f"  Body: {r.text[:300]}")
except Exception as e:
    print(f"  FAIL: {e}")
