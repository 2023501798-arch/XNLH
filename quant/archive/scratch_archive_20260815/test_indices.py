"""
Test fetching CSI 300 / CSI 500 / CSI 1000 component lists.
"""
import os
os.environ.pop('http_proxy', None)
os.environ.pop('https_proxy', None)
os.environ.pop('HTTP_PROXY', None)
os.environ.pop('HTTPS_PROXY', None)

import akshare as ak
import pandas as pd

for name, symbol in [("CSI 300", "000300"), ("CSI 500", "000905"), ("CSI 1000", "000852")]:
    try:
        df = ak.index_stock_cons(symbol=symbol)
        print(f"Index {name} ({symbol}): {len(df)} stocks fetched.")
    except Exception as e:
        print(f"Index {name} failed: {e}")
