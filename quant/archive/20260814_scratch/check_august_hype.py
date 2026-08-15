import sqlite3, pandas as pd, sys
sys.path.insert(0, 'd:/XNLH/quant')
from trading.signal_builder import build_signal

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='HYPE' ORDER BY ts ASC", conn)
oi = pd.read_sql("SELECT * FROM open_interest WHERE symbol='HYPE' ORDER BY ts ASC", conn)
conn.close()

d6 = build_signal('HYPE', ohlcv, oi, lookback=24, threshold=20)
print(d6[(d6.index >= '2026-08-07') & (d6.index <= '2026-08-08 06:00')][['open', 'high', 'low', 'close', 'signal']].to_string())
