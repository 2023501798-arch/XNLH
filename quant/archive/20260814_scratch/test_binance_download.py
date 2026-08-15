"""Test downloading klines from Binance Vision bulk download."""
import requests
import zipfile
import io
import csv

# Binance Vision provides bulk daily/monthly kline files
# Futures: https://data.binance.vision/data/futures/um/daily/klines/ETHUSDT/1h/
# Spot: https://data.binance.vision/data/spot/daily/klines/ETHUSDT/1h/

# Test 1: Download one day of ETHUSDT futures 1h klines
print("=== Test 1: Futures daily kline download (ETHUSDT 1h) ===")
url = "https://data.binance.vision/data/futures/um/daily/klines/ETHUSDT/1h/ETHUSDT-1h-2025-06-01.zip"
try:
    r = requests.get(url, timeout=30)
    print(f"Status: {r.status_code}, Size: {len(r.content)} bytes")
    if r.status_code == 200:
        z = zipfile.ZipFile(io.BytesIO(r.content))
        for name in z.namelist():
            print(f"  File: {name}")
            content = z.read(name).decode('utf-8')
            lines = content.strip().split('\n')
            for i, line in enumerate(lines[:5]):
                print(f"    {line}")
            print(f"  ... total {len(lines)} rows")
    else:
        print(f"  Body: {r.text[:200]}")
except Exception as e:
    print(f"  FAIL: {e}")

# Test 2: Download one day of ETHUSDT spot 1h klines
print("\n=== Test 2: Spot daily kline download (ETHUSDT 1h) ===")
url2 = "https://data.binance.vision/data/spot/daily/klines/ETHUSDT/1h/ETHUSDT-1h-2025-06-01.zip"
try:
    r = requests.get(url2, timeout=30)
    print(f"Status: {r.status_code}, Size: {len(r.content)} bytes")
    if r.status_code == 200:
        z = zipfile.ZipFile(io.BytesIO(r.content))
        for name in z.namelist():
            print(f"  File: {name}")
            content = z.read(name).decode('utf-8')
            lines = content.strip().split('\n')
            for i, line in enumerate(lines[:5]):
                print(f"    {line}")
            print(f"  ... total {len(lines)} rows")
    else:
        print(f"  Body: {r.text[:200]}")
except Exception as e:
    print(f"  FAIL: {e}")

# Test 3: Check monthly file availability
print("\n=== Test 3: Futures monthly kline download (ETHUSDT 1h 2025-06) ===")
url3 = "https://data.binance.vision/data/futures/um/monthly/klines/ETHUSDT/1h/ETHUSDT-1h-2025-06.zip"
try:
    r = requests.get(url3, timeout=30)
    print(f"Status: {r.status_code}, Size: {len(r.content)} bytes")
    if r.status_code == 200:
        z = zipfile.ZipFile(io.BytesIO(r.content))
        for name in z.namelist():
            print(f"  File: {name}")
            content = z.read(name).decode('utf-8')
            lines = content.strip().split('\n')
            print(f"  ... total {len(lines)} rows")
            # Check first and last row
            print(f"  First: {lines[0]}")
            print(f"  Last:  {lines[-1]}")
    else:
        print(f"  Body: {r.text[:200]}")
except Exception as e:
    print(f"  FAIL: {e}")
