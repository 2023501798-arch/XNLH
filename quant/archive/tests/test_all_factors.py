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

aave = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='AAVE-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
aave['ts'] = pd.to_datetime(aave['ts'])
aave = aave.set_index('ts')

spcx = con.execute("SELECT timestamp as ts, open, high, low, close, vol FROM spcx_1h ORDER BY timestamp").fetchdf()
spcx['ts'] = pd.to_datetime(spcx['ts'])
spcx = spcx.set_index('ts')
con.close()

close = btc['close']
ret = close.pct_change()
vol_z = (btc['vol'] - btc['vol'].rolling(100).mean()) / (btc['vol'].rolling(100).std() + 1e-10)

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

# AAVE
btc_ret_1h = btc['close'].reindex(aave.index, method='ffill').pct_change()
sig_aave = pd.Series(0, index=aave.index, dtype=int)
i = 100
while i < len(aave) - 4:
    if not np.isnan(btc_ret_1h.iloc[i]) and btc_ret_1h.iloc[i] < -0.02:
        for j in range(4):
            if i+j < len(sig_aave): sig_aave.iloc[i+j] = 1
        i += 4
    else:
        i += 1

# SPCX Short
spcx_close = spcx['close']
spcx_log_ret = np.log(spcx_close / spcx_close.shift(1))
spcx_vol = spcx_log_ret.rolling(12).std() * np.sqrt(12)
spcx_vol_thresh = spcx_vol.quantile(0.7)
spcx_adx = pd.Series(talib.ADX(spcx['high'].values, spcx['low'].values, spcx_close.values, timeperiod=14), index=spcx.index)
spcx_adx_thresh = spcx_adx.quantile(0.7)

sig_spcx = pd.Series(0, index=spcx.index, dtype=int)
i = 100
while i < len(spcx) - 24:
    v = not np.isnan(spcx_vol.iloc[i]) and spcx_vol.iloc[i] > spcx_vol_thresh
    a = not np.isnan(spcx_adx.iloc[i]) and spcx_adx.iloc[i] > spcx_adx_thresh
    if v or a:
        for j in range(24):
            if i+j < len(sig_spcx): sig_spcx.iloc[i+j] = -1
        i += 24
    else:
        i += 1

# Backtest
print('=' * 70)
print('  All Factors: Consistent DB Data (2026)')
print('=' * 70)

btc_2026 = btc[btc.index >= '2026-01-01']
engine_btc = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                        pos_size=0.5, fee=0.0002, slippage=0.0005,
                        max_hold=6, leverage=4.0)

print(f'\n  BTC 4H:')
hdr = '  {:<20} {:>8} {:>8} {:>6} {:>6} {:>7}'.format('Factor', 'Ret%', 'MDD', 'PF', 'WR', 'Trades')
sep = '  ' + '-' * 55
print(hdr)
print(sep)

for name, sig in [('ret_6h', sig_ret6h), ('FNG Momentum', sig_fng), ('ret_6h+FNG', sig_combo)]:
    s = sig[sig.index >= '2026-01-01']
    stats, _, _ = engine_btc.run(btc_2026, s)
    print('  {:<20} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7}'.format(
        name, stats['TotalRet%'], stats['MDD%'], stats['PF'], stats['WR%'], stats['Trades']))

# AAVE
aave_2026 = aave[aave.index >= '2026-01-01']
s_aave = sig_aave[sig_aave.index >= '2026-01-01']
engine_aave = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0, pos_size=0.5, fee=0.0002, slippage=0.0005, max_hold=4, leverage=4.0)
stats_a, _, _ = engine_aave.run(aave_2026, s_aave)
print(f'\n  AAVE 1H:')
print('  {:<20} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7}'.format(
    'AAVE Recovery', stats_a['TotalRet%'], stats_a['MDD%'], stats_a['PF'], stats_a['WR%'], stats_a['Trades']))

# SPCX
spcx_2026 = spcx[spcx.index >= '2026-06-03']
s_spcx = sig_spcx[sig_spcx.index >= '2026-06-03']
engine_spcx = SLTPEngine(fixed_sl=0.03, trailing_sl=0, take_profit=0, pos_size=0.5, fee=0.0002, slippage=0.0005, max_hold=24, leverage=4.0)
stats_s, _, _ = engine_spcx.run(spcx_2026, s_spcx)
print(f'\n  SPCX 1H:')
print('  {:<20} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7}'.format(
    'SPCX Short+SL', stats_s['TotalRet%'], stats_s['MDD%'], stats_s['PF'], stats_s['WR%'], stats_s['Trades']))

print('=' * 70)
