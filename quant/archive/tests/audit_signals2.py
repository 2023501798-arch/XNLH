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

sig = pd.Series(0, index=btc.index, dtype=int)
i = 100
while i < len(btc) - 5:
    if ret.iloc[i] < -0.03:
        for j in range(5):
            if i+j < len(sig): sig.iloc[i+j] = 1
        i += 5
    else:
        i += 1

engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

stats, trades, _ = engine.run(btc, sig)

# Check trade dict keys
if trades:
    print('Trade keys:', list(trades[0].keys()))
    print()

# Use SLTPEngine.trades_to_df
tdf = SLTPEngine.trades_to_df(trades)
print('Columns:', list(tdf.columns))
print()
print(tdf.head(10).to_string())
print()

# Count re-entries: trades where entry_idx is within 6 bars of previous exit_idx
entries = tdf['entry_idx'].values
exits = tdf['exit_idx'].values
reentries = []
for i in range(1, len(entries)):
    gap = entries[i] - exits[i-1]
    if gap <= 6:
        reentries.append(i)

print(f'  Total signal groups: 185')
print(f'  Total trades: {len(trades)}')
print(f'  Re-entries (within 6 bars of previous exit): {len(reentries)}')
if reentries:
    print(f'  Re-entry trade indices: {reentries[:15]}')
    print()
    print('  Re-entry examples:')
    for idx in reentries[:5]:
        prev_ret = tdf.iloc[idx-1]['return_pct']
        this_ret = tdf.iloc[idx]['return_pct']
        print(f'    Trade {idx-1}: exit_ret={prev_ret:+.2f}% -> Trade {idx}: reentry_ret={this_ret:+.2f}%')
        print(f'      gap={entries[idx] - exits[idx-1]} bars')
print()
print(f'  This means {len(reentries)} extra trades from signal persisting after max_hold exit')
