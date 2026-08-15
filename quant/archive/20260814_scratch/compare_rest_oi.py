"""
Compare Binance REST API (openInterestHist used by live collector) vs Binance Vision Metrics
"""
import requests
import sqlite3
import pandas as pd
from datetime import datetime, timezone

# 1. Query Binance openInterestHist for BTC (last 10 hours)
url_rest = "https://fapi.binance.com/futures/data/openInterestHist"
# Note: we can test if we can fetch it or check stored values in trading_log.db / alpha_os.db
conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
df_recent_oi = pd.read_sql("SELECT ts, symbol, oi, oi_value FROM open_interest WHERE symbol='BTC' ORDER BY ts DESC LIMIT 10", conn)
print("Recent OI in alpha_os.db (collected by live collector):")
print(df_recent_oi)

df_recent_k = pd.read_sql("SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts DESC LIMIT 10", conn)
print("\nRecent K-lines in alpha_os.db:")
print(df_recent_k)

conn.close()
