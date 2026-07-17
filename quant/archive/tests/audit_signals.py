"""
Audit: Signal Uniqueness
Check if consecutive signal=1 bars cause duplicate entries.
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import duckdb, pandas as pd, numpy as np
from backtest.engine import SLTPEngine

DB = 'D:/XNLH/data/market_data_server.duckdb'
con = duckdb.connect(DB, read_only=True)
btc = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H' ORDER BY ts").fetchdf()
btc['ts'] = pd.to_datetime(btc['ts'])
btc = btc.set_index('ts')
btc = btc[btc.index >= '2020-01-01']
con.close()

close = btc['close']
ret = close.pct_change()

# ret_6h signal (5 consecutive bars of signal=1)
sig = pd.Series(0, index=btc.index, dtype=int)
i = 100
while i < len(btc) - 5:
    if ret.iloc[i] < -0.03:
        for j in range(5):
            if i+j < len(sig): sig.iloc[i+j] = 1
        i += 5
    else:
        i += 1

# Count signal events (groups of consecutive 1s)
signal_starts = 0
in_signal = False
for v in sig:
    if v == 1 and not in_signal:
        signal_starts += 1
        in_signal = True
    elif v == 0:
        in_signal = False

# Run engine and count trades
engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

stats, trades, _ = engine.run(btc, sig)
trade_count = len(trades)

print('=' * 60)
print('  Signal Uniqueness Audit: ret_6h')
print('=' * 60)
print(f'  Total signal=1 bars:     {(sig == 1).sum()}')
print(f'  Signal groups (events):  {signal_starts}')
print(f'  Engine trades:           {trade_count}')
print(f'  Unique entries match?    {"YES" if trade_count == signal_starts else "NO - PROBLEM!"}')
print()

# Show some signal groups
print('  Signal group examples:')
groups = []
start = None
for i, v in enumerate(sig):
    if v == 1 and start is None:
        start = i
    elif v == 0 and start is not None:
        groups.append((start, i - 1))
        start = None

for g in groups[:10]:
    print(f'    Bar {g[0]}-{g[1]} ({g[1]-g[0]+1} bars): date {sig.index[g[0]].strftime("%Y-%m-%d %H:%M")} to {sig.index[g[1]].strftime("%Y-%m-%d %H:%M")}')

print(f'  ... total {len(groups)} groups')
print()

# Also check: are trades matching signal groups?
print('  Trade entry dates vs signal groups:')
for i, t in enumerate(trades[:10]):
    entry_ts = t.get('entry_ts', 'N/A')
    print(f'    Trade {i+1}: entry={entry_ts}')

print('=' * 60)
