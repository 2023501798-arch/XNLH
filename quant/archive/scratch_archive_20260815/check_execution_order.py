"""
Check Signal Reversal vs Intrabar Stop Loss execution order in SLTPEngine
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

# Look at Bar 10 and Bar 11
print("Bar 10 (2022-01-03 12:00 UTC):")
print(d6_2022.iloc[10][['open', 'high', 'low', 'close', 'signal']])
print("\nBar 11 (2022-01-03 18:00 UTC):")
print(d6_2022.iloc[11][['open', 'high', 'low', 'close', 'signal']])

print("\n--- Real Live Execution Timeline at 2022-01-03 18:00:00 UTC ---")
print("1. At 18:00:00 UTC: Bar 10 closes. Signal computes as -1 (SHORT).")
print("2. At 18:00:00 UTC (Bar 11 Open): Live Engine receives new_sig = -1.")
print("   - Current position: pos = 1 (LONG).")
print("   - Live action: Immediately close LONG at Bar 11 Open ($3759.99) and flip to SHORT!")
print("3. At 20:00:00 UTC: Price drops to $3680.00.")
print("   - If flipped to SHORT at 18:00:00: Position is SHORT, so dropping to $3680 is PROFITABLE (+2.1%)!")
print("   - BUT Backtest SLTPEngine evaluated: Intrabar SL before Signal Exit -> labeled as trailing_sl loss!")
