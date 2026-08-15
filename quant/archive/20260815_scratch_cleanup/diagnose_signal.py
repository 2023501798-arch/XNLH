"""Diagnose signal persistence and trailing_sl behavior for SNDK."""
import sys; sys.path.insert(0, 'd:/XNLH')
import sqlite3, pandas as pd, numpy as np
from quant.research.single_asset_2x_backtest import generate_opening_signals
from quant.backtest.engine import SLTPEngine

con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='SNDK' ORDER BY ts ASC", con)
df['ts'] = pd.to_datetime(df['ts']); con.close()

df_sig = generate_opening_signals(df).set_index('ts')

# 1. Check signal persistence
sig = df_sig['signal']
transitions = (sig != sig.shift(1)) & (sig != 0)
entry_indices = transitions[transitions].index

runs = []
for ts in entry_indices:
    idx = df_sig.index.get_loc(ts)
    direction = sig.iloc[idx]
    count = 0
    for j in range(idx, min(idx+10, len(sig))):
        if sig.iloc[j] == direction:
            count += 1
        else:
            break
    runs.append(count)

print("Signal Persistence (how many bars does signal stay +1/-1 per entry):")
print(pd.Series(runs).value_counts().sort_index())
print(f"Mean: {np.mean(runs):.1f}, Median: {np.median(runs):.1f}")
print()

# 2. Run engine and analyze trades
engine = SLTPEngine(
    fixed_sl=0.03, trailing_sl=0.015, take_profit=0.08,
    pos_size=1.0, fee_taker=0.0005, fee_maker=0.0002, slippage=0.0003,
    max_hold=6, leverage=2.0, bars_per_year=8760, bar_hours=1,
    funding_rate_per_8h=0.0001, stop_slippage_mult=3.0,
)
stats, trades, eq = engine.run(df=df_sig, signal=df_sig['signal'], sl_prices=df_sig['sl_price'])

# 3. Analyze exit types and PnL
tdf = pd.DataFrame(trades)
print("Exit type breakdown:")
for et, grp in tdf.groupby('exit_type'):
    avg_pnl = grp['capital_return'].mean() * 100
    count = len(grp)
    wr = (grp['capital_return'] > 0).mean() * 100
    print(f"  {et:25s}: {count:3d} trades, WR={wr:.1f}%, Avg PnL={avg_pnl:+.2f}%")

print(f"\nTotal trades: {len(trades)}, but entry signals: {len(runs)}")
print(f"Ratio trades/entries: {len(trades)/len(runs):.2f}x")
print()

# 4. Check: are trailing_sl stops too tight?
trailing_trades = tdf[tdf['exit_type'] == 'trailing_sl']
if len(trailing_trades) > 0:
    print("Trailing SL trades detail:")
    print(f"  Avg bars held: {trailing_trades['bars_held'].mean():.1f}")
    print(f"  Avg net return: {trailing_trades['net_return'].mean()*100:+.2f}%")
    print(f"  Avg MFE (max favorable): {trailing_trades['mfe'].mean()*100:+.2f}%")
    print(f"  Avg MAE (max adverse):   {trailing_trades['mae'].mean()*100:+.2f}%")
