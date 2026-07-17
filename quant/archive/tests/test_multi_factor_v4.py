"""
Multi-Factor v4: 17 Protocol-Confirmed Candidates
均值回归 + 动量/趋势 + 跨资产
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import duckdb, pandas as pd, numpy as np
from backtest.engine import SLTPEngine

DB = 'D:/XNLH/data/market_data_server.duckdb'
con = duckdb.connect(DB, read_only=True)

btc = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H' ORDER BY ts").fetchdf()
btc['ts'] = pd.to_datetime(btc['ts']); btc = btc.set_index('ts'); btc = btc[btc.index >= '2020-01-01']
btc_ret = btc['close'].pct_change(); close = btc['close']; vol = btc['vol']; high = btc['high']; low = btc['low']

btc_1h = con.execute("SELECT ts, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
btc_1h['ts'] = pd.to_datetime(btc_1h['ts']); btc_1h = btc_1h.set_index('ts'); btc_1h = btc_1h[btc_1h.index >= '2020-01-01']

fr = con.execute("SELECT ts, funding_rate FROM fr_8h WHERE symbol='BTCUSDT' ORDER BY ts").fetchdf()
fr['ts'] = pd.to_datetime(fr['ts']); fr = fr.set_index('ts'); fr.columns = ['fr']

fng = con.execute('SELECT ts, value FROM fng_daily ORDER BY ts').fetchdf()
fng['ts'] = pd.to_datetime(fng['ts']); fng = fng.set_index('ts'); fng.columns = ['fng']

eth_1h = con.execute("SELECT ts, close FROM klines WHERE inst_id='ETH-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
eth_1h['ts'] = pd.to_datetime(eth_1h['ts']); eth_1h = eth_1h.set_index('ts')

nvda_1h = con.execute("SELECT ts, close FROM klines WHERE inst_id='NVDA-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
nvda_1h['ts'] = pd.to_datetime(nvda_1h['ts']); nvda_1h = nvda_1h.set_index('ts')

amd_1h = con.execute("SELECT ts, close FROM klines WHERE inst_id='AMD-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
amd_1h['ts'] = pd.to_datetime(amd_1h['ts']); amd_1h = amd_1h.set_index('ts')

con.close()

vol_ma = vol.rolling(20).mean(); vol_ratio = vol / vol_ma
bar_range = high - low; range_ma = bar_range.rolling(20).mean(); range_ratio = bar_range / range_ma
fr_aligned = fr['fr'].reindex(btc.index, method='ffill').shift(1)
fng_aligned = fng['fng'].reindex(btc.index, method='ffill').shift(1)
ma20 = close.rolling(20).mean(); ma50 = close.rolling(50).mean()
ma100 = close.rolling(100).mean(); ma200 = close.rolling(200).mean()
ema12 = close.ewm(span=12).mean(); ema26 = close.ewm(span=26).mean()
macd = ema12 - ema26; macd_signal = macd.ewm(span=9).mean(); macd_hist = macd - macd_signal

# ============================================================
# All 17 signals
# ============================================================
sigs = {}

# 均值回归 (8)
s = pd.Series(0, index=btc.index, dtype=int); i = 100; le = -999
while i < len(btc)-5:
    if btc_ret.iloc[i] < -0.03:
        if i-le > 5:
            for j in range(5): s.iloc[i+j] = 1
        le = min(i+5,len(s)-1); i += 5
    else: i += 1
sigs['ret6h'] = s

s = pd.Series(0, index=btc.index, dtype=int); i = 100; le = -999
while i < len(btc)-12:
    if not np.isnan(fr_aligned.iloc[i]) and fr_aligned.iloc[i] < -0.0003:
        if i-le > 12:
            for j in range(12): s.iloc[i+j] = 1
        le = min(i+12,len(s)-1); i += 12
    else: i += 1
sigs['FR'] = s

s = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fng_aligned.iloc[i]) and fng_aligned.iloc[i] < 25 and btc_ret.iloc[i] < -0.03:
        for j in range(5): s.iloc[i+j] = 1
sigs['H7'] = s

s = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fr_aligned.iloc[i]) and fr_aligned.iloc[i] < -0.0002 and vol_ratio.iloc[i] > 1.5:
        for j in range(5): s.iloc[i+j] = 1
sigs['H22'] = s

ret_3 = close.pct_change(3); ret_6 = close.pct_change(6)
s = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if ret_3.iloc[i] < -0.02 and ret_6.iloc[i] < -0.05:
        if abs(ret_3.iloc[i]) < abs(ret_6.iloc[i] - ret_3.iloc[i]) * 0.5:
            for j in range(5): s.iloc[i+j] = 1
sigs['H16'] = s

s = pd.Series(0, index=btc.index, dtype=int)
for i in range(21, len(btc)-6):
    if all(range_ratio.iloc[i-j] > 1.5 for j in range(3)) and btc_ret.iloc[i] < 0:
        for j in range(5): s.iloc[i+j] = 1
sigs['H12b'] = s

fr_chg5 = fr_aligned.diff(5)
s = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if btc_ret.iloc[i] < -0.02 and not np.isnan(fr_chg5.iloc[i]) and fr_chg5.iloc[i] > 0.0003:
        for j in range(5): s.iloc[i+j] = 1
sigs['H18b'] = s

fng_chg3 = fng_aligned.diff(3)
s = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fng_chg3.iloc[i]) and fng_chg3.iloc[i] > 15:
        for j in range(5): s.iloc[i+j] = 1
sigs['H20'] = s

# 动量/趋势 (4)
s = pd.Series(0, index=btc.index, dtype=int)
for i in range(200, len(btc)-6):
    if ma20.iloc[i] > ma50.iloc[i] > ma100.iloc[i] > ma200.iloc[i]:
        if not (ma20.iloc[i-1] > ma50.iloc[i-1] > ma100.iloc[i-1] > ma200.iloc[i-1]):
            for j in range(5): s.iloc[i+j] = 1
sigs['M6'] = s

s = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if close.iloc[i] > ma50.iloc[i] and ma20.iloc[i] > ma50.iloc[i]:
        if btc_ret.iloc[i] < -0.01 and vol_ratio.iloc[i] < 0.7:
            for j in range(5): s.iloc[i+j] = 1
sigs['M7'] = s

s = pd.Series(0, index=btc.index, dtype=int)
for i in range(30, len(btc)-6):
    if macd.iloc[i] > 0 and macd_hist.iloc[i] > 0 and macd_hist.iloc[i-1] <= 0 and close.iloc[i] > ma50.iloc[i]:
        for j in range(5): s.iloc[i+j] = 1
sigs['M13'] = s

s = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(fr_aligned.iloc[i]) and fr_aligned.iloc[i] < -0.0002 and close.iloc[i] > ma50.iloc[i]:
        for j in range(5): s.iloc[i+j] = 1
sigs['M18'] = s

# 跨资产 (5)
eth_ret = eth_1h['close'].pct_change()
eth_led = eth_ret.shift(1).reindex(btc.index, method='ffill')
s = pd.Series(0, index=btc.index, dtype=int); i = 100; le = -999
while i < len(btc)-5:
    if not np.isnan(eth_led.iloc[i]) and eth_led.iloc[i] < -0.04:
        if i-le > 5:
            for j in range(5): s.iloc[i+j] = 1
        le = min(i+5,len(s)-1); i += 5
    else: i += 1
sigs['ETH'] = s

nvda_ret = nvda_1h['close'].pct_change()
nvda_led = nvda_ret.shift(4).reindex(btc.index, method='ffill')
s = pd.Series(0, index=btc.index, dtype=int); i = 100; le = -999
while i < len(btc)-5:
    if not np.isnan(nvda_led.iloc[i]) and nvda_led.iloc[i] < -0.02:
        if i-le > 5:
            for j in range(5): s.iloc[i+j] = 1
        le = min(i+5,len(s)-1); i += 5
    else: i += 1
sigs['NVDA_crash'] = s

amd_ret = amd_1h['close'].pct_change()
amd_led = amd_ret.shift(8).reindex(btc.index, method='ffill')
s = pd.Series(0, index=btc.index, dtype=int); i = 100; le = -999
while i < len(btc)-5:
    if not np.isnan(amd_led.iloc[i]) and amd_led.iloc[i] < -0.02:
        if i-le > 5:
            for j in range(5): s.iloc[i+j] = 1
        le = min(i+5,len(s)-1); i += 5
    else: i += 1
sigs['AMD'] = s

btc1h_ret = btc_1h['close'].pct_change()
btc1h_led = btc1h_ret.shift(8).reindex(btc.index, method='ffill')
s = pd.Series(0, index=btc.index, dtype=int); i = 100; le = -999
while i < len(btc)-5:
    if not np.isnan(btc1h_led.iloc[i]) and btc1h_led.iloc[i] < -0.03:
        if i-le > 5:
            for j in range(5): s.iloc[i+j] = 1
        le = min(i+5,len(s)-1); i += 5
    else: i += 1
sigs['BTC1H'] = s

s = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc)-6):
    if not np.isnan(nvda_led.iloc[i]) and nvda_led.iloc[i] > 0.02 and close.iloc[i] > ma50.iloc[i]:
        for j in range(5): s.iloc[i+j] = 1
sigs['NVDA_up'] = s

# ============================================================
# Combination methods
# ============================================================

sig_any = pd.Series(0, index=btc.index, dtype=int)
sig_maj2 = pd.Series(0, index=btc.index, dtype=int)
sig_maj3 = pd.Series(0, index=btc.index, dtype=int)

for i in range(len(btc)):
    longs = sum(1 for s in sigs.values() if s.iloc[i] == 1)
    if longs >= 1: sig_any.iloc[i] = 1
    if longs >= 2: sig_maj2.iloc[i] = 1
    if longs >= 3: sig_maj3.iloc[i] = 1

engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

print('=' * 80)
print('  Multi-Factor v4: 17 Candidates')
print('=' * 80)

# Individual
print('\n  Individual:')
hdr = '  {:<12} {:>8} {:>8} {:>6} {:>6} {:>7} {:>8}'.format('Factor','Ret%','MDD','PF','WR','N','Sharpe')
print(hdr); print('  '+'-'*65)
for name, sig in sigs.items():
    s, _, eq = engine.run(btc, sig)
    eq_m = eq.copy(); eq_m.index = pd.to_datetime(eq_m.index)
    d = eq_m.resample('D').last().pct_change().dropna()
    sh = d.mean()/d.std()*np.sqrt(365) if len(d)>5 else 0
    print('  {:<12} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f}'.format(
        name, s['TotalRet%'], s['MDD%'], s['PF'], s['WR%'], s['Trades'], sh))

# Combos
print('\n  Combos:')
print(hdr); print('  '+'-'*65)
for name, sig in [('Any(>=1)', sig_any), ('Majority(>=2)', sig_maj2), ('Strong(>=3)', sig_maj3)]:
    s, _, eq = engine.run(btc, sig)
    eq_m = eq.copy(); eq_m.index = pd.to_datetime(eq_m.index)
    d = eq_m.resample('D').last().pct_change().dropna()
    sh = d.mean()/d.std()*np.sqrt(365) if len(d)>5 else 0
    final = eq.iloc[-1] * 470
    print('  {:<12} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f}  ${:.0f}'.format(
        name, s['TotalRet%'], s['MDD%'], s['PF'], s['WR%'], s['Trades'], sh, final))

# Best combo year-by-year
print('\n  Majority(>=2) Year-by-Year:')
hdr_y = '  {:<6} {:>8} {:>8} {:>6} {:>6} {:>7} {:>8}'.format('Year','Ret%','MDD','PF','WR','N','Sharpe')
print(hdr_y); print('  '+'-'*60)
for year in range(2020, 2027):
    start = f'{year}-01-01'; end = f'{year+1}-01-01' if year < 2026 else '2027-01-01'
    btc_y = btc[(btc.index >= start) & (btc.index < end)]
    sig_y = sig_maj2[(sig_maj2.index >= start) & (sig_maj2.index < end)]
    if len(btc_y) == 0 or sig_y.sum() == 0: continue
    s, _, eq_y = engine.run(btc_y, sig_y)
    eq_y2 = eq_y.copy(); eq_y2.index = pd.to_datetime(eq_y2.index)
    d = eq_y2.resample('D').last().pct_change().dropna()
    sh = d.mean()/d.std()*np.sqrt(365) if len(d)>5 else 0
    print('  {:<6} {:>+7.1f}% {:>7.1f}% {:>5.2f} {:>5.0f}% {:>7} {:>8.3f}'.format(
        year, s['TotalRet%'], s['MDD%'], s['PF'], s['WR%'], s['Trades'], sh))

# Monthly
s_any, _, eq_any = engine.run(btc, sig_maj2)
eq_m = eq_any.copy(); eq_m.index = pd.to_datetime(eq_m.index)
print('\n  Monthly (Majority>=2):')
prev = 1.0
for ts, val in eq_m.resample('ME').last().items():
    ret_pct = (val/prev-1)*100
    bar = '+'*max(0,int(ret_pct/3)) if ret_pct > 0 else '-'*max(0,int(-ret_pct/3))
    print(f'    {ts.strftime("%Y-%m")} {ret_pct:>+7.1f}%  {bar}')
    prev = val

# Factor contribution
print('\n  Factor Contribution (Majority>=2):')
tdf = SLTPEngine.trades_to_df(engine.run(btc, sig_maj2)[1])
hdr_f = '  {:<12} {:>6} {:>10} {:>8} {:>10}'.format('Factor','N','AvgRet%','WR%','TotalRet%')
print(hdr_f); print('  '+'-'*50)
for fname, fsig in sigs.items():
    ft = []
    for _, t in tdf.iterrows():
        ei = int(t['entry_idx'])
        if ei < len(fsig) and fsig.iloc[ei] == 1: ft.append(t['return_pct'])
    if ft:
        ft = np.array(ft)
        print('  {:<12} {:>6} {:>+9.2f}% {:>7.0f}% {:>+9.1f}%'.format(
            fname, len(ft), ft.mean(), (ft>0).mean()*100, ft.sum()))

final = eq_any.iloc[-1] * 470
peak = eq_any.max() * 470
print(f'\n  $470: Peak=${peak:.0f} Final=${final:.0f} Profit=${final-470:.0f} Multiple={final/470:.1f}x')
print('=' * 80)
