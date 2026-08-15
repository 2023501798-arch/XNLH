"""
Test fetching CSI All-Share (000985) and broad-market indices constituents from Sina.
"""
import os, sys, time
import pandas as pd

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

import akshare as ak

indices = [
    ("000985", "中证全指 (CSI All-Share)"),
    ("000852", "中证1000 (CSI 1000)"),
    ("000905", "中证500 (CSI 500)"),
    ("000300", "沪深300 (CSI 300)"),
    ("399006", "创业板指 (ChiNext)"),
    ("000688", "科创50 (STAR 50)")
]

all_dfs = []
for code, name in indices:
    try:
        t0 = time.time()
        df = ak.index_stock_cons(symbol=code)
        print(f"[{code}] {name:25s}: {len(df)} constituents ({time.time()-t0:.2f}s)")
        all_dfs.append(df)
    except Exception as e:
        print(f"[{code}] {name:25s}: Failed ({e})")

if all_dfs:
    combined = pd.concat(all_dfs).drop_duplicates(subset=[all_dfs[0].columns[0]])
    print(f"\nTotal Unique Constituents Across Indices: {len(combined)} stocks!")
