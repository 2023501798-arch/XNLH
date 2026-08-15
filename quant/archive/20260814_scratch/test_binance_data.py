"""Test fetching klines from Binance Vision data API and Futures API."""
import requests
import json

# Test 1: Binance Vision public data (no geo-block)
print("=== Test 1: data.binance.vision (spot) ===")
try:
    url = "https://data.binance.vision/api/v3/klines?symbol=ETHUSDT&interval=1h&limit=3"
    r = requests.get(url, timeout=10)
    print(f"Status: {r.status_code}")
    if r.status_code == 200:
        data = r.json()
        for row in data:
            print(f"  ts={row[0]} open={row[1]} high={row[2]} low={row[3]} close={row[4]} vol={row[5]}")
    else:
        print(f"  Body: {r.text[:200]}")
except Exception as e:
    print(f"  FAIL: {e}")

# Test 2: Binance Futures public data
print("\n=== Test 2: data.binance.vision (futures) ===")
try:
    url = "https://data.binance.vision/api/v3/klines?symbol=ETHUSDT&interval=1h&limit=3"
    r = requests.get(url, timeout=10)
    print(f"Status: {r.status_code}")
    if r.status_code == 200:
        data = r.json()
        for row in data:
            print(f"  ts={row[0]} open={row[1]} high={row[2]} low={row[3]} close={row[4]} vol={row[5]}")
    else:
        print(f"  Body: {r.text[:200]}")
except Exception as e:
    print(f"  FAIL: {e}")

# Test 3: Futures klines via fapi with socks5 proxy
print("\n=== Test 3: fapi.binance.com via socks5://127.0.0.1:10808 ===")
try:
    proxies = {"http": "socks5://127.0.0.1:10808", "https": "socks5://127.0.0.1:10808"}
    url = "https://fapi.binance.com/fapi/v1/klines?symbol=ETHUSDT&interval=1h&limit=3"
    r = requests.get(url, proxies=proxies, timeout=10)
    print(f"Status: {r.status_code}")
    if r.status_code == 200:
        data = r.json()
        for row in data:
            print(f"  ts={row[0]} open={row[1]} high={row[2]} low={row[3]} close={row[4]} vol={row[5]}")
    else:
        print(f"  Body: {r.text[:200]}")
except Exception as e:
    print(f"  FAIL: {e}")

# Test 4: Try direct fapi without proxy
print("\n=== Test 4: fapi.binance.com direct (no proxy) ===")
try:
    url = "https://fapi.binance.com/fapi/v1/klines?symbol=ETHUSDT&interval=1h&limit=3"
    r = requests.get(url, timeout=10)
    print(f"Status: {r.status_code}")
    if r.status_code == 200:
        data = r.json()
        for row in data:
            print(f"  ts={row[0]} open={row[1]} high={row[2]} low={row[3]} close={row[4]} vol={row[5]}")
    else:
        print(f"  Body: {r.text[:200]}")
except Exception as e:
    print(f"  FAIL: {e}")
