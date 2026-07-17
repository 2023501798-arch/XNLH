"""
Fix ret_6h re-entry bug: add cooldown after position exit.

Problem: signal=1 for 5 consecutive bars. After max_hold forces exit,
signal is still active → re-entry → amplified losses.

Solution: Track last exit bar, skip signal for N bars after exit.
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

# Original signal (no cooldown)
sig_raw = pd.Series(0, index=btc.index, dtype=int)
i = 100
while i < len(btc) - 5:
    if ret.iloc[i] < -0.03:
        for j in range(5):
            if i+j < len(sig_raw): sig_raw.iloc[i+j] = 1
        i += 5
    else:
        i += 1

# Signal with cooldown: after any trade exit, suppress signal for cooldown_bars
def make_signal_with_cooldown(ret, cooldown_bars):
    """Generate ret_6h signal with cooldown after position exit."""
    sig = pd.Series(0, index=ret.index, dtype=int)
    i = 100
    last_exit = -999
    while i < len(ret) - 5:
        if ret.iloc[i] < -0.03:
            # Check cooldown
            if i - last_exit > cooldown_bars:
                for j in range(5):
                    if i+j < len(sig): sig.iloc[i+j] = 1
            # Mark potential exit (5 bars after entry or when signal ends)
            exit_bar = min(i + 5, len(sig) - 1)
            last_exit = exit_bar
            i += 5
        else:
            i += 1
    return sig

# Test different cooldowns
engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

print('=' * 70)
print('  ret_6h Cooldown Analysis')
print('=' * 70)
hdr = '  {:<10} {:>8} {:>8} {:>6} {:>6} {:>7} {:>8}'.format('Cooldown', 'Ret%', 'MDD', 'PF', 'WR', 'Trades', 'ReEntries')
sep = '  ' + '-' * 60
print(hdr)
print(sep)

for cooldown in [0, 1, 2, 3, 5, 8, 10]:
    if cooldown == 0:
        sig = sig_raw
    else:
        sig = make_signal_with_cooldown(ret, cooldown)

    stats, trades, _ = engine.run(btc, sig)

    # Count re-entries
    tdf = SLTPEngine.trades_to_df(trades)
    entries = tdf['entry_idx'].values
    exits = tdf['exit_idx'].values
    reentries = sum(1 for i in range(1, len(entries)) if entries[i] - exits[i-1] <= 6)

    label = f'{cooldown}bars' if cooldown > 0 else 'none'
    print('  {:<10} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8}'.format(
        label, stats['TotalRet%'], stats['MDD%'], stats['PF'], stats['WR%'], stats['Trades'], reentries))

print(sep)

# Year-by-year for best cooldown
print()
print('  Year-by-Year (cooldown=3 bars):')
hdr2 = '  {:<6} {:>8} {:>8} {:>6} {:>6} {:>7}'.format('Year', 'Ret%', 'MDD', 'PF', 'WR', 'Trades')
print(hdr2)
print('  ' + '-' * 50)

sig3 = make_signal_with_cooldown(ret, 3)
for year in range(2020, 2027):
    start = f'{year}-01-01'
    end = f'{year+1}-01-01' if year < 2026 else '2027-01-01'
    btc_y = btc[(btc.index >= start) & (btc.index < end)]
    sig_y = sig3[(sig3.index >= start) & (sig3.index < end)]
    if len(btc_y) == 0 or sig_y.sum() == 0:
        print(f'  {year:<6} (no data)')
        continue
    stats, _, _ = engine.run(btc_y, sig_y)
    print('  {:<6} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7}'.format(
        year, stats['TotalRet%'], stats['MDD%'], stats['PF'], stats['WR%'], stats['Trades']))

print('=' * 70)
