import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import duckdb, pandas as pd, numpy as np
import talib
from backtest.engine import SLTPEngine

DB = 'D:/XNLH/data/market_data_server.duckdb'
con = duckdb.connect(DB, read_only=True)

btc = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H' ORDER BY ts").fetchdf()
btc['ts'] = pd.to_datetime(btc['ts'])
btc = btc.set_index('ts')
btc = btc[btc.index >= '2020-01-01']

fng = con.execute('SELECT ts, value FROM fng_daily ORDER BY ts').fetchdf()
fng['ts'] = pd.to_datetime(fng['ts'])
fng = fng.set_index('ts')
fng.columns = ['fng']
btc['fng'] = fng['fng'].reindex(btc.index, method='ffill').shift(1)
btc['fng_chg'] = btc['fng'].diff(6)

con.close()

close = btc['close']
ret = close.pct_change()

# ret_6h signal
sig_ret6h = pd.Series(0, index=btc.index, dtype=int)
i = 100
while i < len(btc) - 5:
    if ret.iloc[i] < -0.03:
        for j in range(5):
            if i+j < len(sig_ret6h): sig_ret6h.iloc[i+j] = 1
        i += 5
    else:
        i += 1

# FNG signal
sig_fng = pd.Series(0, index=btc.index, dtype=int)
i = 100
while i < len(btc) - 3:
    if not np.isnan(btc['fng_chg'].iloc[i]):
        if btc['fng_chg'].iloc[i] > 10:
            for j in range(3):
                if i+j < len(sig_fng): sig_fng.iloc[i+j] = 1
            i += 3
        elif btc['fng_chg'].iloc[i] < -10:
            for j in range(3):
                if i+j < len(sig_fng): sig_fng.iloc[i+j] = -1
            i += 3
        else:
            i += 1
    else:
        i += 1

# Combo
sig_combo = pd.Series(0, index=btc.index, dtype=int)
i = 100
while i < len(btc) - 6:
    if ret.iloc[i] < -0.03:
        for j in range(5):
            if i+j < len(sig_combo): sig_combo.iloc[i+j] = 1
        i += 5
    elif not np.isnan(btc['fng_chg'].iloc[i]) and btc['fng_chg'].iloc[i] > 10:
        for j in range(3):
            if i+j < len(sig_combo): sig_combo.iloc[i+j] = 1
        i += 3
    elif not np.isnan(btc['fng_chg'].iloc[i]) and btc['fng_chg'].iloc[i] < -10:
        for j in range(3):
            if i+j < len(sig_combo): sig_combo.iloc[i+j] = -1
        i += 3
    else:
        i += 1

# Year-by-year backtest
engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

print('=' * 80)
print('  Year-by-Year: ret_6h + FNG Combo (BTC 4H, 4x, 50%)')
print('=' * 80)

hdr = '  {:<6} {:>8} {:>8} {:>6} {:>6} {:>7}'.format('Year', 'Ret%', 'MDD', 'PF', 'WR', 'Trades')
sep = '  ' + '-' * 50
print(hdr)
print(sep)

for year in range(2020, 2027):
    start = f'{year}-01-01'
    end = f'{year+1}-01-01' if year < 2026 else '2027-01-01'
    btc_y = btc[(btc.index >= start) & (btc.index < end)]
    sig_combo_y = sig_combo[(sig_combo.index >= start) & (sig_combo.index < end)]
    if len(btc_y) == 0 or sig_combo_y.sum() == 0:
        print(f'  {year:<6} (no data)')
        continue
    stats, _, _ = engine.run(btc_y, sig_combo_y)
    print('  {:<6} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7}'.format(
        year, stats['TotalRet%'], stats['MDD%'], stats['PF'], stats['WR%'], stats['Trades']))

print(sep)

# Also run ret_6h only and FNG only
for label, sig in [('ret_6h', sig_ret6h), ('FNG', sig_fng)]:
    print(f'\n  {label} only:')
    print(hdr)
    print(sep)
    for year in range(2020, 2027):
        start = f'{year}-01-01'
        end = f'{year+1}-01-01' if year < 2026 else '2027-01-01'
        btc_y = btc[(btc.index >= start) & (btc.index < end)]
        sig_y = sig[(sig.index >= start) & (sig.index < end)]
        if len(btc_y) == 0 or sig_y.sum() == 0:
            print(f'  {year:<6} (no data)')
            continue
        stats, _, _ = engine.run(btc_y, sig_y)
        print('  {:<6} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7}'.format(
            year, stats['TotalRet%'], stats['MDD%'], stats['PF'], stats['WR%'], stats['Trades']))
    print(sep)

print('=' * 80)
