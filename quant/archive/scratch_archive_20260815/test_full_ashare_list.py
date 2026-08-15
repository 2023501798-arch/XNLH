"""
Test fetching full A-share stock list and benchmark parallel fetching speed.
"""
import sys, os, time
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd
import duckdb

# Remove proxies
os.environ.pop('http_proxy', None)
os.environ.pop('https_proxy', None)
os.environ.pop('HTTP_PROXY', None)
os.environ.pop('HTTPS_PROXY', None)

import akshare as ak

print("Fetching full A-share market spot list...")
t0 = time.time()
df_spot = ak.stock_zh_a_spot_em()
print(f"Fetched {len(df_spot)} stocks in {time.time()-t0:.2f}s!")
print("Columns:", list(df_spot.columns)[:8])
print("Sample rows:")
print(df_spot[['代码', '名称', '最新价', '涨跌幅', '成交量', '成交额', '换手率', '总市值']].head(5))

# Filter out non-A or ST if needed (or keep all)
symbols = []
for code in df_spot['代码']:
    c = str(code).zfill(6)
    prefix = "sh" if c.startswith("6") else ("bj" if c.startswith(("4", "8", "9")) else "sz")
    symbols.append(f"{prefix}{c}")

print(f"\nTotal standardized symbols: {len(symbols)}")
print(f"Sample: {symbols[:10]}")
