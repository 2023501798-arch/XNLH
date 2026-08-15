"""
Fetch real-time 24h volume rankings from Binance Futures and Spot API.
"""
import sys, os, time, json
import requests
import pandas as pd

# Test direct or proxy connection to Binance public endpoints
proxies_to_try = [
    None,
    {'http': 'http://127.0.0.1:7890', 'https': 'http://127.0.0.1:7890'},
    {'http': 'http://127.0.0.1:7897', 'https': 'http://127.0.0.1:7897'},
    {'http': 'http://127.0.0.1:10809', 'https': 'http://127.0.0.1:10809'},
    {'http': 'http://127.0.0.1:10808', 'https': 'http://127.0.0.1:10808'},
]

def fetch_binance_24hr_tickers():
    url = "https://fapi.binance.com/fapi/v1/ticker/24hr"
    
    for px in proxies_to_try:
        try:
            r = requests.get(url, proxies=px, timeout=6)
            if r.status_code == 200:
                data = r.json()
                print(f"[Binance API] Connected successfully (proxy: {px})! Received {len(data)} futures tickers.")
                return data
        except Exception as e:
            continue
    
    # Fallback to Spot if Futures fails
    spot_url = "https://api.binance.com/api/v3/ticker/24hr"
    for px in proxies_to_try:
        try:
            r = requests.get(spot_url, proxies=px, timeout=6)
            if r.status_code == 200:
                data = r.json()
                print(f"[Binance Spot API] Connected successfully (proxy: {px})! Received {len(data)} spot tickers.")
                return data
        except Exception as e:
            continue
    
    return None

data = fetch_binance_24hr_tickers()
if not data:
    print("Could not connect to Binance API directly, searching web for latest Binance 24h volume...")
    sys.exit(1)

df = pd.DataFrame(data)
# Filter USDT pairs
df = df[df['symbol'].str.endswith('USDT')].copy()
for col in ['lastPrice', 'priceChangePercent', 'quoteVolume', 'volume', 'highPrice', 'lowPrice']:
    if col in df.columns:
        df[col] = pd.to_numeric(df[col], errors='coerce')

df = df.sort_values('quoteVolume', ascending=False).reset_index(drop=True)

print("=" * 95)
print(f"  【币安实时 24 小时成交额排名前 20 大标的榜单 (Binance 24H Top Volume)】")
print("=" * 95)
print(f"{'排名':4s} | {'交易对 (Symbol)':16s} | {'最新价 (Price)':14s} | {'24h 涨跌幅':12s} | {'24h 成交额 (USDT)':22s} | {'24h 振幅'}")
print("-" * 95)

for idx, r in df.head(20).iterrows():
    sym = r['symbol']
    price = r['lastPrice']
    chg = r['priceChangePercent']
    vol_usd = r['quoteVolume']
    high = r['highPrice']
    low = r['lowPrice']
    amp = ((high - low) / (low + 1e-8)) * 100
    
    # Format volume nicely in Millions / Billions
    if vol_usd >= 1e9:
        vol_str = f"${vol_usd / 1e9:.2f} B (十亿美元)"
    else:
        vol_str = f"${vol_usd / 1e6:.2f} M (百万美元)"
        
    print(f"{idx+1:02d}   | {sym:16s} | {price:14.4f} | {chg:+10.2f}% | {vol_str:22s} | {amp:6.2f}%")

print("=" * 95)
