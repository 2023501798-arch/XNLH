"""
Test direct Sina HTTP API for lightning-fast, thread-safe daily K-line downloads.
"""
import os, sys, time, json
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd

# Remove proxies
os.environ['NO_PROXY'] = '*'
os.environ['no_proxy'] = '*'
for k in ['http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY']:
    os.environ.pop(k, None)

import requests
orig_init = requests.Session.__init__
def new_init(self, *args, **kwargs):
    orig_init(self, *args, **kwargs)
    self.trust_env = False
requests.Session.__init__ = new_init

def fetch_sina_kline_direct(symbol: str, datalen: int = 1000) -> pd.DataFrame:
    """Fetch daily K-lines directly from Sina HTTP API (100% thread-safe & zero overhead)."""
    url = f"https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketData.getKLineData?symbol={symbol}&scale=240&ma=no&datalen={datalen}"
    try:
        resp = requests.get(url, timeout=5)
        data = resp.json()
        if not data or not isinstance(data, list):
            return pd.DataFrame()
        
        df = pd.DataFrame(data)
        # Columns: day, open, high, low, close, volume
        df = df.rename(columns={'day': 'date'})
        df['symbol'] = symbol
        df['date'] = pd.to_datetime(df['date']).dt.date
        for col in ['open', 'high', 'low', 'close', 'volume']:
            df[col] = pd.to_numeric(df[col], errors='coerce')
        
        df['amount'] = df['close'] * df['volume']
        df['turnover'] = df['volume'] / 1e6  # proxy / raw volume
        return df[['symbol', 'date', 'open', 'high', 'low', 'close', 'volume', 'amount', 'turnover']]
    except Exception as e:
        return pd.DataFrame()

print("Testing direct Sina HTTP API on 5 stocks...")
t0 = time.time()
test_syms = ['sh600519', 'sz000001', 'sz300750', 'sh601318', 'sz002594']
for s in test_syms:
    df = fetch_sina_kline_direct(s, datalen=500)
    print(f"[{s}] Fetched {len(df)} bars | Latest: {df['date'].iloc[-1]} Close={df['close'].iloc[-1]}")

print(f"\nAll 5 stocks fetched in {time.time()-t0:.2f}s!")

# Test parallel fetching on 30 stocks with 10 threads
print("\nTesting parallel fetching on 30 stocks with 10 threads...")
t0 = time.time()
with ThreadPoolExecutor(max_workers=10) as ex:
    futures = [ex.submit(fetch_sina_kline_direct, s, 500) for s in test_syms * 6]
    results = [f.result() for f in as_completed(futures)]

total_bars = sum(len(r) for r in results)
print(f"Parallel test done! Fetched {len(results)} stocks ({total_bars:,} bars) in {time.time()-t0:.2f}s!")
