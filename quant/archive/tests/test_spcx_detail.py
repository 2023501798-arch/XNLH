"""
SPCX MACD Short 详细回测报告
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import duckdb, pandas as pd, numpy as np
import talib
from backtest.engine import SLTPEngine

con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)
spcx = con.execute('SELECT timestamp, open, high, low, close, vol FROM spcx_15m ORDER BY timestamp').fetchdf()
spcx['timestamp'] = pd.to_datetime(spcx['timestamp'])
spcx = spcx.set_index('timestamp')
con.close()

close = spcx['close']
macd_hist = pd.Series(talib.MACD(close.values)[2], index=close.index)

# MACD Short 信号
macd_short = pd.Series(0, index=spcx.index, dtype=int)
for i in range(len(spcx)):
    if macd_hist.iloc[i] > 0:
        for j in range(24):
            if i + j < len(spcx):
                macd_short.iloc[i + j] = -1

engine = SLTPEngine(fixed_sl=0, trailing_sl=0, take_profit=0,
                    pos_size=0.5, fee=0.0002, slippage=0.0005,
                    max_hold=24, leverage=4.0)

stats, trades, equity = engine.run(spcx, macd_short)
tdf = SLTPEngine.trades_to_df(trades)

print('=' * 65)
print('  SPCX MACD Short - Detailed Report')
print('=' * 65)
print()

for k, v in stats.items():
    if k != 'ExitTypes':
        print(f'  {k}: {v}')
print(f'  Exit Types: {stats.get("ExitTypes", {})}')

print()
print('  Trades:')
print(f'  {"#":<4} {"Dir":<6} {"Entry":>10} {"Exit":>10} {"Ret%":>8} {"Hold":>5} {"Type":<15}')
print(f'  {"-"*60}')
for i, (_, t) in enumerate(tdf.iterrows()):
    print(f'  {i+1:<4} {t["direction"]:<6} {t["entry_price"]:>10.2f} {t["exit_price"]:>10.2f} {t["return_pct"]:>+7.2f}% {t["bars_held"]:>5} {t["exit_type"]:<15}')

print()
print('  Monthly:')
eq = equity.copy()
eq.index = pd.to_datetime(eq.index)
monthly = eq.resample('ME').last()
prev = 1.0
for ts, val in monthly.items():
    ret_pct = (val / prev - 1) * 100
    print(f'    {ts.strftime("%Y-%m")}: {ret_pct:+.1f}%')
    prev = val

final = equity.iloc[-1] * 470
print(f'\n  $470 -> ${final:.0f} (profit: ${final - 470:.0f})')
print('=' * 65)
