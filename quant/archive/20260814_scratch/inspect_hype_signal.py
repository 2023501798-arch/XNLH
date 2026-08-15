"""
Inspect HYPE values in alpha_os.db around 2025-06-01 and compare with K-lines
"""
import sqlite3
import pandas as pd

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')

k = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='HYPE' LIMIT 10", conn)
oi = pd.read_sql("SELECT ts, oi, oi_value FROM open_interest WHERE symbol='HYPE' LIMIT 10", conn)

print("HYPE K-lines first 10 rows:")
print(k)

print("\nHYPE OI first 10 rows:")
print(oi)

# Check join on 6H
from trading.signal_builder import build_signal
d6 = build_signal('HYPE', pd.read_sql("SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol='HYPE'", conn),
                         pd.read_sql("SELECT ts, symbol, oi_value FROM open_interest WHERE symbol='HYPE'", conn))

print("\nHYPE 6H first 10 rows after build_signal:")
print(d6[['open', 'high', 'low', 'close', 'oiv', 'chg', 'signal']].head(15))

conn.close()
