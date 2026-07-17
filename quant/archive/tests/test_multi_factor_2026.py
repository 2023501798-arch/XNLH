import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
import duckdb, pandas as pd, numpy as np
import requests
from backtest.engine import SLTPEngine

con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)
btc = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H' ORDER BY ts").fetchdf()
btc['ts'] = pd.to_datetime(btc['ts'])
btc = btc.set_index('ts')
btc = btc[btc.index >= '2020-01-01']
con.close()

fng_resp = requests.get('https://api.alternative.me/fng/?limit=365', timeout=10)
fng = pd.DataFrame(fng_resp.json()['data'])
fng['fng'] = fng['value'].astype(int)
fng['ts'] = pd.to_datetime(fng['timestamp'].astype(int), unit='s')
fng = fng.set_index('ts')
btc['fng'] = fng['fng'].reindex(btc.index, method='ffill')
btc['fng_chg'] = btc['fng'].diff(6)

close = btc['close']
ret = close.pct_change()

signal = pd.Series(0, index=btc.index, dtype=int)
i = 100
while i < len(btc) - 6:
    if ret.iloc[i] < -0.03:
        for j in range(5):
            if i+j < len(signal): signal.iloc[i+j] = 1
        i += 5
    elif not np.isnan(btc['fng_chg'].iloc[i]) and btc['fng_chg'].iloc[i] > 10:
        for j in range(3):
            if i+j < len(signal): signal.iloc[i+j] = 1
        i += 3
    elif not np.isnan(btc['fng_chg'].iloc[i]) and btc['fng_chg'].iloc[i] < -10:
        for j in range(3):
            if i+j < len(signal): signal.iloc[i+j] = -1
        i += 3
    else:
        i += 1

btc_2026 = btc[btc.index >= '2026-01-01']
sig_2026 = signal[signal.index >= '2026-01-01']

engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=6, leverage=4.0)

stats, trades, equity = engine.run(btc_2026, sig_2026)
tdf = SLTPEngine.trades_to_df(trades)

print('=' * 65)
print('  Multi-Factor: 2026 (4x, 50%)')
print('=' * 65)
print()
for k, v in stats.items():
    if k != 'ExitTypes':
        print(f'  {k}: {v}')
print(f'  Exit Types: {stats.get("ExitTypes", {})}')

print()
print('  Trades:')
for i, (_, t) in enumerate(tdf.iterrows()):
    d = t['direction']
    ep = t['entry_price']
    xp = t['exit_price']
    r = t['return_pct']
    h = t['bars_held']
    print(f'  {i+1:>3} {d:<6} {ep:>10.2f} -> {xp:>10.2f}  {r:>+7.2f}%  hold={h}')

eq = equity.copy()
eq.index = pd.to_datetime(eq.index)
monthly = eq.resample('ME').last()
prev = 1.0
print()
print('  Monthly:')
for ts, val in monthly.items():
    ret_pct = (val / prev - 1) * 100
    print(f'    {ts.strftime("%Y-%m")}: {ret_pct:+.1f}%')
    prev = val

final = equity.iloc[-1] * 470
print(f'\n  $470 -> ${final:.0f} (profit: ${final - 470:.0f})')
print('=' * 65)
