"""
Fetch live Binance 24hr tickers using exact local proxy on port 10808 / 10809.
"""
import sys, os, time, json
import requests
import pandas as pd

proxies_to_test = [
    {'http': 'socks5h://127.0.0.1:10808', 'https': 'socks5h://127.0.0.1:10808'},
    {'http': 'http://127.0.0.1:10809', 'https': 'http://127.0.0.1:10809'},
    {'http': 'socks5://127.0.0.1:10808', 'https': 'socks5://127.0.0.1:10808'},
    {'http': 'http://127.0.0.1:10808', 'https': 'http://127.0.0.1:10808'},
]

data = None
for px in proxies_to_test:
    try:
        url = "https://fapi.binance.com/fapi/v1/ticker/24hr"
        r = requests.get(url, proxies=px, timeout=5)
        if r.status_code == 200:
            data = r.json()
            print(f"Connected to Binance Futures successfully using {px}!")
            break
    except Exception as e:
        continue

if not data:
    for px in proxies_to_test:
        try:
            url = "https://api.binance.com/api/v3/ticker/24hr"
            r = requests.get(url, proxies=px, timeout=5)
            if r.status_code == 200:
                data = r.json()
                print(f"Connected to Binance Spot successfully using {px}!")
                break
        except Exception:
            continue

if not data:
    print("Direct proxy failed, fallback...")
    sys.exit(1)

df = pd.DataFrame(data)
df = df[df['symbol'].str.endswith('USDT')].copy()
for col in ['lastPrice', 'priceChangePercent', 'quoteVolume', 'volume', 'highPrice', 'lowPrice']:
    if col in df.columns:
        df[col] = pd.to_numeric(df[col], errors='coerce')

df = df.sort_values('quoteVolume', ascending=False).reset_index(drop=True)

print("\n" + "=" * 100)
print("  【币安合约市场 24 小时真实成交额排行榜 (Top 25 活跃标的)】")
print("=" * 100)
print(f"{'排名':4s} | {'交易对 (Symbol)':16s} | {'最新价格':14s} | {'24h 涨跌幅':12s} | {'24h 成交额 (USDT)':24s} | {'24h 振幅'}")
print("-" * 100)

for idx, r in df.head(25).iterrows():
    sym = r['symbol']
    price = r['lastPrice']
    chg = r['priceChangePercent']
    vol_usd = r['quoteVolume']
    high = r['highPrice']
    low = r['lowPrice']
    amp = ((high - low) / (low + 1e-8)) * 100
    
    if vol_usd >= 1e9:
        vol_str = f"${vol_usd / 1e9:6.2f} B (十亿美元)"
    else:
        vol_str = f"${vol_usd / 1e6:6.1f} M (百万美元)"
        
    print(f"{idx+1:02d}   | {sym:16s} | {price:14.4f} | {chg:+10.2f}% | {vol_str:24s} | {amp:6.2f}%")

print("=" * 100)
