"""
Multi-Factor v2: Stop Loss Optimization
Position fixed at 50%, test different SL levels.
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
btc_ret = btc['close'].pct_change()

btc_1h = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
btc_1h['ts'] = pd.to_datetime(btc_1h['ts'])
btc_1h = btc_1h.set_index('ts')
btc_1h = btc_1h[btc_1h.index >= '2020-01-01']

fr = con.execute("SELECT ts, funding_rate FROM fr_8h WHERE symbol='BTCUSDT' ORDER BY ts").fetchdf()
fr['ts'] = pd.to_datetime(fr['ts'])
fr = fr.set_index('ts')
fr.columns = ['fr']
btc_1h['fr'] = fr['fr'].reindex(btc_1h.index, method='ffill')

nvda = con.execute("SELECT ts, close FROM klines WHERE inst_id='NVDA-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
nvda['ts'] = pd.to_datetime(nvda['ts'])
nvda = nvda.set_index('ts')
nvda_ret_1h = nvda['close'].pct_change()

xau = con.execute("SELECT ts, close FROM klines WHERE inst_id='XAU-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
xau['ts'] = pd.to_datetime(xau['ts'])
xau = xau.set_index('ts')
xau_ret_1h = xau['close'].pct_change()

con.close()

# Signals
sig_ret6h = pd.Series(0, index=btc.index, dtype=int)
i = 100
last_exit = -999
while i < len(btc) - 5:
    if btc_ret.iloc[i] < -0.03:
        if i - last_exit > 5:
            for j in range(5):
                if i+j < len(sig_ret6h): sig_ret6h.iloc[i+j] = 1
        last_exit = min(i + 5, len(sig_ret6h) - 1)
        i += 5
    else:
        i += 1

fr_shifted = btc_1h['fr'].shift(1)
sig_fr_4h = pd.Series(0, index=btc.index, dtype=int)
for idx in btc.index:
    mask = (btc_1h.index >= idx - pd.Timedelta(hours=3)) & (btc_1h.index <= idx)
    fr_window = fr_shifted[mask]
    if len(fr_window) > 0 and (fr_window < -0.0003).any():
        sig_fr_4h.loc[idx] = 1

sig_fr = pd.Series(0, index=btc.index, dtype=int)
i = 100
last_exit = -999
while i < len(btc) - 12:
    if sig_fr_4h.iloc[i] == 1:
        if i - last_exit > 12:
            for j in range(12):
                if i+j < len(sig_fr): sig_fr.iloc[i+j] = 1
        last_exit = min(i + 12, len(sig_fr) - 1)
        i += 12
    else:
        i += 1

nvda_led = nvda_ret_1h.shift(4)
nvda_aligned = nvda_led.reindex(btc.index, method='ffill')
sig_nvda = pd.Series(0, index=btc.index, dtype=int)
i = 100
last_exit = -999
while i < len(btc) - 5:
    if not np.isnan(nvda_aligned.iloc[i]) and nvda_aligned.iloc[i] < -0.02:
        if i - last_exit > 5:
            for j in range(5):
                if i+j < len(sig_nvda): sig_nvda.iloc[i+j] = 1
        last_exit = min(i + 5, len(sig_nvda) - 1)
        i += 5
    else:
        i += 1

xau_led = xau_ret_1h.shift(1)
xau_aligned = xau_led.reindex(btc.index, method='ffill')
sig_xau = pd.Series(0, index=btc.index, dtype=int)
i = 100
last_exit = -999
while i < len(btc) - 5:
    if not np.isnan(xau_aligned.iloc[i]) and xau_aligned.iloc[i] > 0.01:
        if i - last_exit > 5:
            for j in range(5):
                if i+j < len(sig_xau): sig_xau.iloc[i+j] = -1
        last_exit = min(i + 5, len(sig_xau) - 1)
        i += 5
    else:
        i += 1

sig = pd.Series(0, index=btc.index, dtype=int)
for i in range(len(btc)):
    s = sig_ret6h.iloc[i] + sig_fr.iloc[i] + sig_nvda.iloc[i] + sig_xau.iloc[i]
    if s > 0:
        sig.iloc[i] = 1
    elif s < 0:
        sig.iloc[i] = -1

# ============================================================
# Stop Loss Sweep
# ============================================================
print('=' * 85)
print('  Stop Loss Optimization (50% position, 4x leverage)')
print('=' * 85)

# ATR for dynamic stops
atr14 = pd.Series(0.0, index=btc.index)
for i in range(1, len(btc)):
    h = btc['high'].iloc[i]
    l = btc['low'].iloc[i]
    pc = btc['close'].iloc[i-1]
    tr = max(h - l, abs(h - pc), abs(l - pc))
    atr14.iloc[i] = tr
atr14 = atr14.rolling(14).mean()
atr_pct = atr14 / btc['close']

hdr = '  {:<25} {:>8} {:>8} {:>6} {:>6} {:>7} {:>8} {:>10}'.format(
    'Config', 'Ret%', 'MDD', 'PF', 'WR', 'Trades', 'Sharpe', '$470->')
print(hdr)
print('  ' + '-' * 80)

# Baseline (no SL)
engine_base = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                          pos_size=0.5, fee=0.0002, slippage=0.0005,
                          max_hold=6, leverage=4.0)
stats_b, _, eq_b = engine_base.run(btc, sig)
eq_bm = eq_b.copy()
eq_bm.index = pd.to_datetime(eq_bm.index)
daily_b = eq_bm.resample('D').last().pct_change().dropna()
sharpe_b = daily_b.mean() / daily_b.std() * np.sqrt(365)
print('  {:<25} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f} {:>10}'.format(
    'No SL (baseline)', stats_b['TotalRet%'], stats_b['MDD%'], stats_b['PF'],
    stats_b['WR%'], stats_b['Trades'], sharpe_b, f'${eq_b[-1]*470:.0f}'))

# Fixed SL sweep
for sl in [0.04, 0.05, 0.06, 0.07, 0.08, 0.10, 0.12, 0.15]:
    engine = SLTPEngine(fixed_sl=sl, trailing_sl=0, take_profit=0,
                        pos_size=0.5, fee=0.0002, slippage=0.0005,
                        max_hold=6, leverage=4.0)
    stats, _, eq = engine.run(btc, sig)
    eq_m = eq.copy()
    eq_m.index = pd.to_datetime(eq_m.index)
    daily = eq_m.resample('D').last().pct_change().dropna()
    sharpe = daily.mean() / daily.std() * np.sqrt(365) if len(daily) > 5 else 0
    label = f'Fixed SL {sl*100:.0f}%'
    print('  {:<25} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f} {:>10}'.format(
        label, stats['TotalRet%'], stats['MDD%'], stats['PF'],
        stats['WR%'], stats['Trades'], sharpe, f'${eq[-1]*470:.0f}'))

# Trailing SL sweep
for tsl in [0.04, 0.05, 0.06, 0.08, 0.10]:
    engine = SLTPEngine(fixed_sl=0, trailing_sl=tsl, take_profit=0,
                        pos_size=0.5, fee=0.0002, slippage=0.0005,
                        max_hold=6, leverage=4.0)
    stats, _, eq = engine.run(btc, sig)
    eq_m = eq.copy()
    eq_m.index = pd.to_datetime(eq_m.index)
    daily = eq_m.resample('D').last().pct_change().dropna()
    sharpe = daily.mean() / daily.std() * np.sqrt(365) if len(daily) > 5 else 0
    label = f'Trailing SL {tsl*100:.0f}%'
    print('  {:<25} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f} {:>10}'.format(
        label, stats['TotalRet%'], stats['MDD%'], stats['PF'],
        stats['WR%'], stats['Trades'], sharpe, f'${eq[-1]*470:.0f}'))

# ATR-based dynamic SL
for atr_mult in [2.0, 2.5, 3.0, 4.0, 5.0]:
    sl_prices = btc['close'] * (1 - atr_pct * atr_mult)
    engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                        pos_size=0.5, fee=0.0002, slippage=0.0005,
                        max_hold=6, leverage=4.0)
    stats, _, eq = engine.run(btc, sig, sl_prices=sl_prices)
    eq_m = eq.copy()
    eq_m.index = pd.to_datetime(eq_m.index)
    daily = eq_m.resample('D').last().pct_change().dropna()
    sharpe = daily.mean() / daily.std() * np.sqrt(365) if len(daily) > 5 else 0
    avg_sl = (atr_pct * atr_mult).mean() * 100
    label = f'ATR {atr_mult:.1f}x (avg {avg_sl:.1f}%)'
    print('  {:<25} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f} {:>10}'.format(
        label, stats['TotalRet%'], stats['MDD%'], stats['PF'],
        stats['WR%'], stats['Trades'], sharpe, f'${eq[-1]*470:.0f}'))

# Fixed SL + Trailing combo
print('\n  Fixed SL + Trailing combos:')
print('  ' + '-' * 80)
for fsl, tsl in [(0.05, 0.03), (0.05, 0.05), (0.06, 0.03), (0.06, 0.04),
                  (0.07, 0.03), (0.07, 0.05), (0.08, 0.04), (0.08, 0.05),
                  (0.10, 0.05)]:
    engine = SLTPEngine(fixed_sl=fsl, trailing_sl=tsl, take_profit=0,
                        pos_size=0.5, fee=0.0002, slippage=0.0005,
                        max_hold=6, leverage=4.0)
    stats, _, eq = engine.run(btc, sig)
    eq_m = eq.copy()
    eq_m.index = pd.to_datetime(eq_m.index)
    daily = eq_m.resample('D').last().pct_change().dropna()
    sharpe = daily.mean() / daily.std() * np.sqrt(365) if len(daily) > 5 else 0
    label = f'FSL {fsl*100:.0f}% + TSL {tsl*100:.0f}%'
    print('  {:<25} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f} {:>10}'.format(
        label, stats['TotalRet%'], stats['MDD%'], stats['PF'],
        stats['WR%'], stats['Trades'], sharpe, f'${eq[-1]*470:.0f}'))

# Take Profit sweep (with no SL, just TP)
print('\n  Take Profit only (no SL):')
print('  ' + '-' * 80)
for tp in [0.03, 0.04, 0.05, 0.06, 0.08, 0.10]:
    engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=tp,
                        pos_size=0.5, fee=0.0002, slippage=0.0005,
                        max_hold=6, leverage=4.0)
    stats, _, eq = engine.run(btc, sig)
    eq_m = eq.copy()
    eq_m.index = pd.to_datetime(eq_m.index)
    daily = eq_m.resample('D').last().pct_change().dropna()
    sharpe = daily.mean() / daily.std() * np.sqrt(365) if len(daily) > 5 else 0
    label = f'TP {tp*100:.0f}%'
    print('  {:<25} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f} {:>10}'.format(
        label, stats['TotalRet%'], stats['MDD%'], stats['PF'],
        stats['WR%'], stats['Trades'], sharpe, f'${eq[-1]*470:.0f}'))

# Best config year-by-year
print('\n  Best risk-adjusted config year-by-year:')
print('  ' + '-' * 70)
hdr_y = '  {:<6} {:>8} {:>8} {:>6} {:>6} {:>7} {:>8}'.format(
    'Year', 'Ret%', 'MDD', 'PF', 'WR', 'Trades', 'Sharpe')
print(hdr_y)
print('  ' + '-' * 65)

# Use ATR 3x as the "best" risk-adjusted SL
best_sl_prices = btc['close'] * (1 - atr_pct * 3.0)
best_engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                          pos_size=0.5, fee=0.0002, slippage=0.0005,
                          max_hold=6, leverage=4.0)

for year in range(2020, 2027):
    start = f'{year}-01-01'
    end = f'{year+1}-01-01' if year < 2026 else '2027-01-01'
    btc_y = btc[(btc.index >= start) & (btc.index < end)]
    sig_y = sig[(sig.index >= start) & (sig.index < end)]
    sl_y = best_sl_prices[(best_sl_prices.index >= start) & (best_sl_prices.index < end)]
    if len(btc_y) == 0 or sig_y.sum() == 0:
        continue
    s, _, eq_y = best_engine.run(btc_y, sig_y, sl_prices=sl_y)
    eq_y2 = eq_y.copy()
    eq_y2.index = pd.to_datetime(eq_y2.index)
    daily = eq_y2.resample('D').last().pct_change().dropna()
    sharpe_y = daily.mean() / daily.std() * np.sqrt(365) if len(daily) > 5 else 0
    print('  {:<6} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f}'.format(
        year, s['TotalRet%'], s['MDD%'], s['PF'], s['WR%'], s['Trades'], sharpe_y))

print('=' * 85)
