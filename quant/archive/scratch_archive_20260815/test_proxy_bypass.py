"""
Test bypassing proxies via NO_PROXY and requests session trust_env=False.
"""
import os, sys, time
import urllib.request
import json
import pandas as pd

os.environ['NO_PROXY'] = '*'
os.environ['no_proxy'] = '*'
for k in ['http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'all_proxy']:
    os.environ.pop(k, None)

import requests
# Monkeypatch requests.Session to ignore system proxy
orig_init = requests.Session.__init__
def new_init(self, *args, **kwargs):
    orig_init(self, *args, **kwargs)
    self.trust_env = False
requests.Session.__init__ = new_init

import akshare as ak

print("Testing direct EastMoney connection...")
try:
    df_spot = ak.stock_zh_a_spot_em()
    print(f"Success! Fetched {len(df_spot)} stocks.")
    print(df_spot.head(3))
except Exception as e:
    print(f"EastMoney failed: {e}")
    print("\nTesting Sina Index Constituents fallback (CSI 1000 + CSI 300 + CSI 500)...")
    df_300 = ak.index_stock_cons(symbol="000300")
    df_500 = ak.index_stock_cons(symbol="000905")
    df_1000 = ak.index_stock_cons(symbol="000852")
    combined = pd.concat([df_300, df_500, df_1000]).drop_duplicates(subset=[df_300.columns[0]])
    print(f"Success! Combined 300 + 500 + 1000 constituents: {len(combined)} stocks.")
