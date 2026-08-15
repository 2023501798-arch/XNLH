"""
Test Corrected Signal Priority vs Intrabar SL Priority in Backtest Engine
"""
import sys, os, sqlite3, pandas as pd
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from trading.signal_builder import build_signal

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='ETH' ORDER BY ts ASC", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest WHERE symbol='ETH' ORDER BY ts ASC", conn)
conn.close()

d6 = build_signal('ETH', ohlcv_raw, oi_raw, lookback=24, threshold=20)
d6_2022 = d6[(d6.index >= '2022-01-01') & (d6.index <= '2022-12-31')].copy()

# Let's see what happens on 2022-01-03 18:00 if Signal Exit / Reversal happens at Open (t=0)
print("=== 2022-01-03 18:00 (Bar 11) Comparison ===")
print("If Signal Priority at Open (t=0):")
print("  - At 18:00:00 (Open of Bar 11), new_sig = -1 (SHORT).")
print("  - Position (LONG from 12:00) closes at Open ($3759.99).")
print("  - Return on Trade 1: ($3759.99*(1-0.0005) - $3834.43)/$3834.43 = -1.99% (instead of -3.86%)!")
print("  - Position flips to SHORT at Open ($3759.99).")
print("  - During Bar 11 (at 20:00), price drops to $3680.00.")
print("  - Short position captures profit down to $3680.00 (+2.1%)!")
