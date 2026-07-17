"""
Trend x Volatility 二维 Regime 矩阵
====================================
审计无未来函数后，做完整的二维交叉分析。
"""
import sys
sys.path.insert(0, '/opt/xnlh/quant/backtest')
import ob_signals
ob_signals.DB_PATH = '/opt/xnlh/data/orderbook.db'

from ob_signals import SignalFactory, load_orderbook, split_by_symbol
import pandas as pd
import numpy as np

df = load_orderbook()
print(f"Data: {len(df)} rows, {df['symbol'].nunique()} symbols")
print(f"Range: {df['timestamp'].min()} ~ {df['timestamp'].max()}\n")

coins = split_by_symbol(df)

# Build regime columns for each coin
def add_regime(df_sym):
    df_sym = df_sym.copy()
    # 15min trend (backward-looking, no lookahead)
    price_15m_ago = df_sym['last_price'].shift(450)
    ret_15m = (df_sym['last_price'] - price_15m_ago) / price_15m_ago
    df_sym['ret_15m'] = ret_15m

    # Trend label
    df_sym['trend'] = 'ranging'
    df_sym.loc[ret_15m > 0.003, 'trend'] = 'uptrend'
    df_sym.loc[ret_15m < -0.003, 'trend'] = 'downtrend'

    # 15min volatility
    high_15m = df_sym['last_price'].rolling(450, min_periods=50).max()
    low_15m = df_sym['last_price'].rolling(450, min_periods=50).min()
    range_15m = (high_15m - low_15m) / df_sym['last_price']
    vol_median = range_15m.median()
    df_sym['range_15m'] = range_15m

    df_sym['vol_regime'] = 'normal'
    df_sym.loc[range_15m > vol_median * 2, 'vol_regime'] = 'high_vol'
    df_sym.loc[range_15m < vol_median * 0.5, 'vol_regime'] = 'low_vol'

    # Combined regime
    df_sym['regime'] = df_sym['trend'] + '_' + df_sym['vol_regime']

    return df_sym

regime_coins = {sym: add_regime(df_sym) for sym, df_sym in coins.items()}

# Generate signals
factory = SignalFactory()
short_fn = factory.get('ask_pressure')

all_rows = []
for sym, df_sym in regime_coins.items():
    df_sym = df_sym.copy()
    df_sym['sig'] = short_fn(df_sym, threshold=0.3).values
    all_rows.append(df_sym)

merged = pd.concat(all_rows).sort_values('timestamp').reset_index(drop=True)

# US hours only
merged['hour'] = merged['timestamp'].dt.hour + merged['timestamp'].dt.minute / 60.0
us = merged[(merged['hour'] >= 22.0) | (merged['hour'] < 4.0)].copy()

# Simulate trades
tp = 0.005
sl = 0.01
max_hold = 4.0
slip = 2.0 / 10000

positions = {}
trades = []

for _, row in us.iterrows():
    sym = row['symbol']
    price = row['last_price']
    t = row['timestamp']

    # Exit
    if sym in positions:
        pos = positions[sym]
        ret = (pos['entry_price'] - price) / pos['entry_price']
        hours = (t - pos['entry_time']) / pd.Timedelta(hours=1)
        exit_reason = None
        if ret >= tp:
            exit_reason = 'tp'
        elif ret <= -sl:
            exit_reason = 'sl'
        elif hours >= max_hold:
            exit_reason = 'timeout'

        if exit_reason:
            exit_price = price * (1 + slip)
            actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
            trades.append({
                'symbol': sym, 'pnl_pct': actual_ret * 100,
                'trend': pos['trend'], 'vol': pos['vol'], 'regime': pos['regime'],
                'reason': exit_reason,
            })
            del positions[sym]

    # Entry
    if sym not in positions and row['sig'] == 1:
        entry_price = price * (1 - slip)
        positions[sym] = {
            'entry_price': entry_price, 'entry_time': t,
            'trend': row['trend'], 'vol': row['vol_regime'], 'regime': row['regime'],
        }

# Close remaining
for sym in list(positions.keys()):
    pos = positions[sym]
    last_price = us[us['symbol'] == sym].iloc[-1]['last_price']
    exit_price = last_price * (1 + slip)
    actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
    trades.append({
        'symbol': sym, 'pnl_pct': actual_ret * 100,
        'trend': pos['trend'], 'vol': pos['vol'], 'regime': pos['regime'],
        'reason': 'end_of_data',
    })

# === Results ===
def stats(subset):
    if len(subset) < 3:
        return None
    wins = [t for t in subset if t['pnl_pct'] > 0]
    losses = [t for t in subset if t['pnl_pct'] <= 0]
    wr = len(wins) / len(subset) * 100
    pf = abs(sum(t['pnl_pct'] for t in wins)) / abs(sum(t['pnl_pct'] for t in losses)) if losses and sum(t['pnl_pct'] for t in losses) != 0 else 999
    pnl = sum(t['pnl_pct'] for t in subset)
    return len(subset), wr, pf, pnl

print("=" * 65)
print("  Trend x Volatility 二维矩阵")
print("  ask_pressure<-0.3, US hours, TP0.5/SL1, Hold4h")
print("=" * 65)

# One-dimensional breakdown
print("\n--- 1D: Trend ---")
for trend in ['downtrend', 'ranging', 'uptrend']:
    s = stats([t for t in trades if t['trend'] == trend])
    if s:
        print(f"  {trend:12s}: {s[0]:4d} trades | WR={s[1]:.1f}% | PF={s[2]:.2f} | PnL={s[3]:+.2f}%")

print("\n--- 1D: Volatility ---")
for vol in ['normal', 'high_vol', 'low_vol']:
    s = stats([t for t in trades if t['vol'] == vol])
    if s:
        print(f"  {vol:12s}: {s[0]:4d} trades | WR={s[1]:.1f}% | PF={s[2]:.2f} | PnL={s[3]:+.2f}%")

# 2D Matrix
print("\n--- 2D: Trend x Volatility ---")
print(f"\n  {'':14s} {'Normal':>14s} {'High Vol':>14s} {'Low Vol':>14s}")
print(f"  {'-'*60}")

for trend in ['downtrend', 'ranging', 'uptrend']:
    row_str = f"  {trend:12s}"
    for vol in ['normal', 'high_vol', 'low_vol']:
        s = stats([t for t in trades if t['trend'] == trend and t['vol'] == vol])
        if s:
            cell = f"{s[0]:3d} | WR{s[1]:.0f}% PF{s[2]:.1f}"
        else:
            cell = "  -"
        row_str += f" {cell:>14s}"
    print(row_str)

# Detailed PnL matrix
print(f"\n  {'':14s} {'Normal':>14s} {'High Vol':>14s} {'Low Vol':>14s}")
print(f"  {'-'*60}")
for trend in ['downtrend', 'ranging', 'uptrend']:
    row_str = f"  {trend:12s}"
    for vol in ['normal', 'high_vol', 'low_vol']:
        s = stats([t for t in trades if t['trend'] == trend and t['vol'] == vol])
        if s:
            cell = f"PnL={s[3]:+.2f}%"
        else:
            cell = "  -"
        row_str += f" {cell:>14s}"
    print(row_str)

# Best regime
print(f"\n--- Best Regime 组合 ---")
best = []
for trend in ['downtrend', 'ranging', 'uptrend']:
    for vol in ['normal', 'high_vol', 'low_vol']:
        s = stats([t for t in trades if t['trend'] == trend and t['vol'] == vol])
        if s and s[0] >= 5:
            best.append((trend, vol, s[0], s[1], s[2], s[3]))

best.sort(key=lambda x: x[4], reverse=True)
print(f"  {'Regime':25s} {'#':>4} {'WR%':>6} {'PF':>6} {'PnL':>8}")
print(f"  {'-'*52}")
for trend, vol, n, wr, pf, pnl in best:
    print(f"  {trend+'_'+vol:25s} {n:>4} {wr:>5.1f}% {pf:>5.2f} {pnl:>+7.2f}%")
