import requests, ccxt

PROXY = 'http://127.0.0.1:10808'
proxies = {'http': PROXY, 'https': PROXY}

print("1. Testing fapi.binance.com direct request...")
try:
    r = requests.get('https://fapi.binance.com/fapi/v1/klines', params={'symbol': 'SNDKUSDT', 'interval': '5m', 'limit': 5}, proxies=proxies, timeout=10)
    print(f"Status: {r.status_code}, data length: {len(r.json())}")
    print(f"Sample: {r.json()[0]}")
except Exception as e:
    print(f"fapi direct failed: {e}")

print("\n2. Testing ccxt.binanceusdm...")
try:
    ex = ccxt.binanceusdm({
        'proxies': proxies,
        'timeout': 10000,
    })
    c = ex.fetch_ohlcv('SNDK/USDT:USDT', timeframe='5m', limit=5)
    print(f"ccxt binanceusdm success! Sample: {c[-1]}")
except Exception as e:
    print(f"ccxt binanceusdm failed: {e}")

print("\n3. Testing OKX for SPCX...")
try:
    r = requests.get('https://www.okx.com/api/v5/market/candles', params={'instId': 'SPCX-USDT', 'bar': '5m', 'limit': 5}, proxies=proxies, timeout=10)
    print(f"OKX Status: {r.status_code}, length: {len(r.json().get('data', []))}")
    print(f"Sample: {r.json().get('data', [])[:1]}")
except Exception as e:
    print(f"OKX failed: {e}")
