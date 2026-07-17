import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import duckdb, pandas as pd, numpy as np
from backtest.engine import SLTPEngine

con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)
btc = con.execute("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
btc['ts'] = pd.to_datetime(btc['ts'])
btc = btc.set_index('ts')

close = btc['close']
volume = btc['vol']
ret = close.pct_change()
vol_z = (volume - volume.rolling(100).mean()) / (volume.rolling(100).std() + 1e-10)

THRESHOLD = -0.02
VOL_THRESH = 1.0
HOLD = 24

# Short signal: 跌>2% + 放量 → 做空
signal = pd.Series(0, index=btc.index, dtype=int)
for i in range(100, len(btc) - HOLD):
    if ret.iloc[i] < THRESHOLD and vol_z.iloc[i] > VOL_THRESH:
        for j in range(HOLD):
            if i + j < len(signal):
                signal.iloc[i + j] = -1  # 做空

# 2026 回测
btc_2026 = btc[btc.index >= '2026-01-01']
signal_2026 = signal[signal.index >= '2026-01-01']

engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=HOLD, leverage=4.0)
stats, trades, equity = engine.run(btc_2026, signal_2026)

print('=' * 60)
print('  Panic Continuation Short: 2026')
print('  BTC 1h <-2% + vol>1sigma -> SHORT, 24h')
print('  4x leverage, 50% position')
print('=' * 60)
for k, v in stats.items():
    if k != 'ExitTypes':
        print(f'  {k}: {v}')
print(f'  Exit Types: {stats.get("ExitTypes", {})}')

from backtest.engine import SLTPEngine as E
tdf = E.trades_to_df(trades)
if not tdf.empty:
    print('\n  Trades:')
    for _, t in tdf.iterrows():
        print(f'  {t["direction"]:<6} ret={t["return_pct"]:+.2f}% hold={t.get("bars_held",0)}')

start = 470
val = equity.iloc[-1] * start
print(f'\n  Start: $470\n  Final: ${val:.0f} (profit: ${val - start:.0f})')

con.close()
print('\nDone.')
