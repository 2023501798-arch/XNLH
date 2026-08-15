"""
Test AKShare with proxies disabled for domestic endpoints, plus test Sina / Tencent / BaoStock.
"""
import os
# Bypass proxy for domestic endpoints
os.environ['NO_PROXY'] = 'eastmoney.com,sina.com.cn,qq.com,127.0.0.1,localhost'
os.environ.pop('http_proxy', None)
os.environ.pop('https_proxy', None)
os.environ.pop('HTTP_PROXY', None)
os.environ.pop('HTTPS_PROXY', None)

import akshare as ak
import pandas as pd
import time

print("=" * 60)
print("1. Testing Eastmoney without proxy...")
t0 = time.time()
try:
    df_bar = ak.stock_zh_a_hist(symbol="600519", period="daily", start_date="20230101", end_date="20260814", adjust="qfq")
    print(f"   Success! Fetched {len(df_bar)} bars in {time.time()-t0:.2f}s")
    print(df_bar.tail(3))
except Exception as e:
    print(f"   Eastmoney failed: {e}")

print("\n2. Testing Sina daily bars...")
t0 = time.time()
try:
    df_sina = ak.stock_zh_a_daily(symbol="sh600519", start_date="20230101", end_date="20260814", adjust="qfq")
    print(f"   Success! Fetched {len(df_sina)} bars from Sina in {time.time()-t0:.2f}s")
    print(df_sina.tail(3))
except Exception as e:
    print(f"   Sina failed: {e}")
