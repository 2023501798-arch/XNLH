"""
Test AKShare data fetching for CSI 1000 / CSI 300 constituents and historical daily bars.
"""
import akshare as ak
import pandas as pd
import time

print("=" * 60)
print("1. Fetching CSI 300 Index Components...")
t0 = time.time()
try:
    df_csi300 = ak.index_stock_cons(symbol="000300")
    print(f"   Success! Fetched {len(df_csi300)} stocks in {time.time()-t0:.2f}s")
    print(df_csi300.head(3))
except Exception as e:
    print(f"   Failed to fetch CSI 300: {e}")

print("\n2. Fetching Sample Stock Daily Bars (e.g. 600519 贵州茅台 / 000001 平安银行)...")
t0 = time.time()
try:
    # qfq: 前复权 (前复权对回测最关键，消除分红除权跳空)
    df_bar = ak.stock_zh_a_hist(symbol="600519", period="daily", start_date="20230101", end_date="20260814", adjust="qfq")
    print(f"   Success! Fetched {len(df_bar)} bars in {time.time()-t0:.2f}s")
    print(df_bar.tail(3))
except Exception as e:
    print(f"   Failed to fetch stock bars: {e}")
