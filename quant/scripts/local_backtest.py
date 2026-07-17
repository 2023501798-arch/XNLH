"""
Local Backtest — Using Binance data from local databases
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
from backtest.engine import SLTPEngine

# Load OI data (5min, aggregate to 1H)
print('Loading OI data...')
conn = sqlite3.connect('D:/XNLH/data/binance_metrics.db')
oi_data = {}
for sym in ['BTCUSDT', 'HYPEUSDT', 'ZECUSDT']:
    df = pd.read_sql(f'SELECT ts, oi_value FROM metrics_5m WHERE symbol="{sym}" ORDER BY ts', conn)
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    # Aggregate to 1H
    df = df.resample('1h').last().dropna()
    oi_data[sym.replace('USDT', '')] = df
conn.close()

# Load OHLCV data (1H)
print('Loading OHLCV data...')
conn = sqlite3.connect('D:/XNLH/data/clean_data.db')
ohlcv_data = {}
for sym in ['BTC', 'HYPE', 'ZEC']:
    df = pd.read_sql(f'SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol="{sym}-USDT-SWAP" ORDER BY ts', conn)
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    ohlcv_data[sym] = df
conn.close()

# Merge and compute factor
print('Computing factor...')
symbols = ['BTC', 'HYPE', 'ZEC']
data = {}

for sym in symbols:
    df = ohlcv_data[sym].join(oi_data[sym], how='inner')
    df['oi_chg'] = df['oi_value'].pct_change(24)
    data[sym] = df.dropna()
    print(f'  {sym}: {len(df)} rows, {df.index[0]} -> {df.index[-1]}')

# Run backtest
print('\nRunning backtest...')
ic_weights = {'BTC': 0.496, 'HYPE': 0.271, 'ZEC': 0.233}

equity_curves = {}
all_trades = {}

for sym in symbols:
    df = data[sym].copy()
    lookback = 168
    df['pctile'] = df['oi_chg'].rolling(lookback).apply(lambda x: (x < x.iloc[-1]).mean(), raw=False)
    signal = pd.Series(0, index=df.index)
    signal[df['pctile'] >= 0.80] = 1
    signal[df['pctile'] <= 0.20] = -1

    engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, pos_size=0.33, fee=0.0002, slippage=0.0005, max_hold=24, bars_per_year=2190, leverage=1.0)
    stats, trades, equity = engine.run(df, signal)
    equity_curves[sym] = pd.Series(equity, index=df.index)
    all_trades[sym] = trades
    print(f'  {sym}: {len(trades)} trades, Sharpe={stats["Sharpe"]:.2f}, Return={stats["AnnRet%"]:.1f}%')

# Combine portfolio
print('\nCombining portfolio...')
common_idx = equity_curves[symbols[0]].index
for sym in symbols[1:]:
    common_idx = common_idx.intersection(equity_curves[sym].index)

for sym in symbols:
    equity_curves[sym] = equity_curves[sym].reindex(common_idx).ffill()

hourly_returns = {}
for sym in symbols:
    hourly_returns[sym] = equity_curves[sym].pct_change().fillna(0)

portfolio_return = pd.Series(0.0, index=common_idx)
for sym in symbols:
    portfolio_return += hourly_returns[sym] * ic_weights[sym]

portfolio_equity = (1 + portfolio_return).cumprod()

# Filter to 2026
start = pd.Timestamp('2026-01-01')
eq = portfolio_equity[portfolio_equity.index >= start]
eq_usdt = eq * 500

# Metrics
total_return = (eq.iloc[-1] / eq.iloc[0] - 1) * 100
running_max = eq.cummax()
drawdown = (eq - running_max) / running_max
max_dd = drawdown.min() * 100
sharpe = eq.pct_change().mean() / eq.pct_change().std() * np.sqrt(8760)

print('\n' + '=' * 60)
print('LOCAL BACKTEST RESULTS')
print('=' * 60)
print(f'Period: {eq.index[0].strftime("%Y-%m-%d")} to {eq.index[-1].strftime("%Y-%m-%d")}')
print(f'Initial: 500.00 USDT')
print(f'Final: {eq_usdt.iloc[-1]:.2f} USDT')
print(f'Total Return: {total_return:+.2f}%')
print(f'Sharpe: {sharpe:.2f}')
print(f'Max Drawdown: {max_dd:.2f}%')

# Monthly
print('\nMonthly Returns:')
monthly = eq.resample('ME').last()
for i in range(1, len(monthly)):
    ret = (monthly.iloc[i] / monthly.iloc[i-1] - 1) * 100
    print(f'  {monthly.index[i].strftime("%Y-%m")}: {ret:+.2f}%')
