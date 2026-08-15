"""
Trace step-by-step execution on bar 10 and 11
"""
import sys, os, sqlite3, pandas as pd
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='ETH' ORDER BY ts ASC", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest WHERE symbol='ETH' ORDER BY ts ASC", conn)
conn.close()

d6 = build_signal('ETH', ohlcv_raw, oi_raw, lookback=24, threshold=20)
d6_2022 = d6[(d6.index >= '2022-01-01') & (d6.index <= '2022-12-31')].copy()

# Look at bars 9, 10, 11, 12 in d6_2022
for idx in range(8, 14):
    ts = d6_2022.index[idx]
    row = d6_2022.iloc[idx]
    print(f"Bar {idx}: {ts} | Open: ${row['open']:.2f} High: ${row['high']:.2f} Low: ${row['low']:.2f} Close: ${row['close']:.2f} | Signal: {row['signal']}")
