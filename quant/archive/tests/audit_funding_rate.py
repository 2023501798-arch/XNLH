"""
Four-Layer Audit: BTC Funding Rate Long

Alpha Card already exists. Now do:
1. Look-ahead bias check
2. Signal uniqueness
3. Year-by-year breakdown
4. Threshold sensitivity

Data: fr_8h table, BTC funding rate 2020-2026
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import duckdb, pandas as pd, numpy as np
from backtest.engine import SLTPEngine

DB = 'D:/XNLH/data/market_data_server.duckdb'
con = duckdb.connect(DB, read_only=True)

# BTC 1H klines
btc = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
btc['ts'] = pd.to_datetime(btc['ts'])
btc = btc.set_index('ts')
btc = btc[btc.index >= '2020-01-01']

# Funding rate 8h
fr = con.execute("SELECT ts, funding_rate FROM fr_8h WHERE symbol='BTCUSDT' ORDER BY ts").fetchdf()
fr['ts'] = pd.to_datetime(fr['ts'])
fr = fr.set_index('ts')
fr.columns = ['fr']

con.close()

# Align FR to BTC 1H index (ffill since FR updates every 8h)
btc['fr'] = fr['fr'].reindex(btc.index, method='ffill')

# Test different look-ahead shifts
print('=' * 70)
print('  BTC Funding Rate Long — Four-Layer Audit')
print('=' * 70)

engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=48, leverage=4.0)

# ① Look-ahead bias
print()
print('  ① Look-Ahead Bias Check')
print('  ' + '-' * 55)

for shift_bars in [0, 1, 2, 4, 8]:
    fr_shifted = btc['fr'].shift(shift_bars)

    sig = pd.Series(0, index=btc.index, dtype=int)
    i = 100
    while i < len(btc) - 48:
        if not np.isnan(fr_shifted.iloc[i]) and fr_shifted.iloc[i] < -0.0003:
            for j in range(48):
                if i+j < len(sig): sig.iloc[i+j] = 1
            i += 48
        else:
            i += 1

    stats_all, _, _ = engine.run(btc, sig)
    btc_2026 = btc[btc.index >= '2026-01-01']
    sig_2026 = sig[sig.index >= '2026-01-01']
    stats_26, _, _ = engine.run(btc_2026, sig_2026)
    safe = 'SAFE' if shift_bars >= 1 else 'RISK'
    print(f'  shift={shift_bars:<2} ALL: Ret={stats_all["TotalRet%"]:+.1f}% PF={stats_all["PF"]:.2f} N={stats_all["Trades"]:>4}  |  2026: Ret={stats_26["TotalRet%"]:+.1f}% PF={stats_26["PF"]:.2f} N={stats_26["Trades"]:>3}  [{safe}]')

# ② Signal uniqueness
print()
print('  ② Signal Uniqueness')
print('  ' + '-' * 55)

fr_shifted = btc['fr'].shift(1)  # safe shift
sig = pd.Series(0, index=btc.index, dtype=int)
i = 100
while i < len(btc) - 48:
    if not np.isnan(fr_shifted.iloc[i]) and fr_shifted.iloc[i] < -0.0003:
        for j in range(48):
            if i+j < len(sig): sig.iloc[i+j] = 1
        i += 48
    else:
        i += 1

stats, trades, _ = engine.run(btc, sig)
tdf = SLTPEngine.trades_to_df(trades)
entries = tdf['entry_idx'].values
exits = tdf['exit_idx'].values
reentries = sum(1 for i in range(1, len(entries)) if entries[i] - exits[i-1] <= 48)

# Count signal groups
signal_starts = 0
in_signal = False
for v in sig:
    if v == 1 and not in_signal:
        signal_starts += 1
        in_signal = True
    elif v == 0:
        in_signal = False

print(f'  Signal=1 bars: {(sig == 1).sum()}')
print(f'  Signal groups: {signal_starts}')
print(f'  Engine trades: {len(trades)}')
print(f'  Re-entries: {reentries}')
print(f'  Match: {"YES" if len(trades) == signal_starts else "NO"}')

# ③ Year-by-year
print()
print('  ③ Year-by-Year Breakdown')
print('  ' + '-' * 55)

hdr = '  {:<6} {:>8} {:>8} {:>6} {:>6} {:>7}'.format('Year', 'Ret%', 'MDD', 'PF', 'WR', 'Trades')
print(hdr)
print('  ' + '-' * 50)

for year in range(2020, 2027):
    start = f'{year}-01-01'
    end = f'{year+1}-01-01' if year < 2026 else '2027-01-01'
    btc_y = btc[(btc.index >= start) & (btc.index < end)]
    sig_y = sig[(sig.index >= start) & (sig.index < end)]
    if len(btc_y) == 0 or sig_y.sum() == 0:
        print(f'  {year:<6} (no data)')
        continue
    s, _, _ = engine.run(btc_y, sig_y)
    print('  {:<6} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7}'.format(
        year, s['TotalRet%'], s['MDD%'], s['PF'], s['WR%'], s['Trades']))

# ④ Threshold sensitivity
print()
print('  ④ Threshold Sensitivity')
print('  ' + '-' * 55)

hdr2 = '  {:<15} {:>8} {:>8} {:>6} {:>6} {:>7}'.format('Threshold', 'Ret%', 'MDD', 'PF', 'WR', 'Trades')
print(hdr2)
print('  ' + '-' * 55)

for thresh in [-0.0001, -0.0002, -0.0003, -0.0005, -0.0008, -0.001, -0.0015]:
    sig_t = pd.Series(0, index=btc.index, dtype=int)
    i = 100
    while i < len(btc) - 48:
        if not np.isnan(fr_shifted.iloc[i]) and fr_shifted.iloc[i] < thresh:
            for j in range(48):
                if i+j < len(sig_t): sig_t.iloc[i+j] = 1
            i += 48
        else:
            i += 1
    s, _, _ = engine.run(btc, sig_t)
    label = f'FR<{thresh*100:.2f}%'
    print('  {:<15} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7}'.format(
        label, s['TotalRet%'], s['MDD%'], s['PF'], s['WR%'], s['Trades']))

print('=' * 70)
