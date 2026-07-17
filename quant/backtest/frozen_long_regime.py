"""
冻结做多因子 Regime 分析
========================
imb>0.5 做多, TP 0.5%, SL 1%, Hold 1h
按 Trend x Volatility 矩阵分析表现。
"""
import sys
sys.path.insert(0, '/opt/xnlh/quant/backtest')
import ob_signals
ob_signals.DB_PATH = '/opt/xnlh/data/orderbook.db'

from ob_signals import SignalFactory, load_orderbook, split_by_symbol
import pandas as pd
import numpy as np

df = load_orderbook()
coins = split_by_symbol(df)
factory = SignalFactory()

def compute_regime(df_sym):
    df_sym = df_sym.copy()
    price_15m_ago = df_sym['last_price'].shift(450)
    ret_15m = (df_sym['last_price'] - price_15m_ago) / price_15m_ago
    df_sym['ret_15m'] = ret_15m
    df_sym['trend'] = 'ranging'
    df_sym.loc[ret_15m > 0.003, 'trend'] = 'uptrend'
    df_sym.loc[ret_15m < -0.003, 'trend'] = 'downtrend'
    high = df_sym['last_price'].rolling(450, min_periods=50).max()
    low = df_sym['last_price'].rolling(450, min_periods=50).min()
    range_15m = (high - low) / df_sym['last_price']
    vol_median = range_15m.median()
    df_sym['range_15m'] = range_15m
    df_sym['vol_regime'] = 'normal'
    df_sym.loc[range_15m > vol_median * 2, 'vol_regime'] = 'high_vol'
    df_sym.loc[range_15m < vol_median * 0.5, 'vol_regime'] = 'low_vol'
    df_sym['total_depth'] = df_sym['bid_wall_20'] + df_sym['ask_wall_20']
    return df_sym

# imb>0.5 signal (frozen long)
signal_fn = factory.get('imb_short')  # imb_short returns 1 when imbalance > threshold

all_rows = []
for sym, df_sym in coins.items():
    df_sym = compute_regime(df_sym)
    df_sym['sig'] = signal_fn(df_sym, threshold=0.5).values
    all_rows.append(df_sym)

merged = pd.concat(all_rows).sort_values('timestamp').reset_index(drop=True)

# Frozen params: TP 0.5%, SL 1%, Hold 1h
tp = 0.005
sl = 0.01
max_hold = 1.0
slip = 2.0 / 10000

positions = {}
trades = []

for _, row in merged.iterrows():
    sym = row['symbol']
    price = row['last_price']
    t = row['timestamp']

    # Exit
    if sym in positions:
        pos = positions[sym]
        ret = (price - pos['entry_price']) / pos['entry_price']
        hours = (t - pos['entry_time']) / pd.Timedelta(hours=1)
        exit_reason = None
        if ret >= tp:
            exit_reason = 'tp'
        elif ret <= -sl:
            exit_reason = 'sl'
        elif hours >= max_hold:
            exit_reason = 'timeout'

        if exit_reason:
            exit_price = price * (1 - slip)
            actual_ret = (exit_price - pos['entry_price']) / pos['entry_price']
            trades.append({
                'symbol': sym, 'pnl_pct': actual_ret * 100, 'reason': exit_reason,
                'trend': pos['trend'], 'vol': pos['vol'],
                'depth': pos['depth'], 'imbalance': pos['imb'],
            })
            del positions[sym]

    # Entry
    if sym not in positions and row['sig'] == 1:
        hour = t.hour + t.minute / 60.0
        if not (hour >= 22.0 or hour < 4.0):
            continue
        entry_price = price * (1 + slip)
        positions[sym] = {
            'entry_price': entry_price, 'entry_time': t,
            'trend': row['trend'], 'vol': row['vol_regime'],
            'depth': row['total_depth'], 'imb': row['imbalance'],
        }

# Close remaining
for sym in list(positions.keys()):
    pos = positions[sym]
    last_price = merged[merged['symbol'] == sym].iloc[-1]['last_price']
    exit_price = last_price * (1 - slip)
    actual_ret = (exit_price - pos['entry_price']) / pos['entry_price']
    trades.append({
        'symbol': sym, 'pnl_pct': actual_ret * 100, 'reason': 'end_of_data',
        'trend': pos['trend'], 'vol': pos['vol'],
        'depth': pos['depth'], 'imbalance': pos['imb'],
    })

tdf = pd.DataFrame(trades)
print(f"冻结做多因子: imb>0.5 LONG, TP 0.5%, SL 1%, Hold 1h")
print(f"Total trades: {len(tdf)}\n")

def pf_calc(sub):
    if len(sub) < 3: return None
    w = sub[sub['pnl_pct'] > 0]
    l = sub[sub['pnl_pct'] <= 0]
    wr = len(w) / len(sub) * 100
    pf = abs(w['pnl_pct'].sum()) / abs(l['pnl_pct'].sum()) if len(l) > 0 and l['pnl_pct'].sum() != 0 else 999
    pnl = sub['pnl_pct'].sum()
    return len(sub), round(wr, 1), round(pf, 2), round(pnl, 2)

# Overall
total = pf_calc(tdf)
print(f"Overall: {total[0]} trades | WR={total[1]}% | PF={total[2]} | PnL={total[3]:+.2f}%")

# Exit reasons
for reason in ['tp', 'sl', 'timeout', 'end_of_data']:
    sub = tdf[tdf['reason'] == reason]
    if len(sub) == 0: continue
    print(f"  {reason:12s}: {len(sub):4d} ({len(sub)/len(tdf)*100:.0f}%) avg={sub['pnl_pct'].mean():+.3f}%")

# Trend x Volatility
print(f"\n--- Trend x Volatility ---")
print(f"  {'':14s} {'Normal':>14s} {'High Vol':>14s} {'Low Vol':>14s}")
print(f"  {'-'*60}")
for trend in ['downtrend', 'ranging', 'uptrend']:
    row = f"  {trend:12s}"
    for vol in ['normal', 'high_vol', 'low_vol']:
        s = pf_calc(tdf[(tdf['trend'] == trend) & (tdf['vol'] == vol)])
        if s:
            cell = f"{s[0]:3d} PF{s[2]:.1f}"
        else:
            cell = "  -"
        row += f" {cell:>14s}"
    print(row)

# PnL matrix
print(f"\n  {'':14s} {'Normal':>14s} {'High Vol':>14s} {'Low Vol':>14s}")
print(f"  {'-'*60}")
for trend in ['downtrend', 'ranging', 'uptrend']:
    row = f"  {trend:12s}"
    for vol in ['normal', 'high_vol', 'low_vol']:
        s = pf_calc(tdf[(tdf['trend'] == trend) & (tdf['vol'] == vol)])
        if s:
            cell = f"PnL={s[3]:+.1f}%"
        else:
            cell = "  -"
        row += f" {cell:>14s}"
    print(row)

# Per-symbol
print(f"\n--- Per Symbol ---")
print(f"  {'Symbol':12s} {'#':>4s} {'WR%':>6s} {'PF':>6s} {'PnL':>8s}")
print(f"  {'-'*40}")
for sym in sorted(tdf['symbol'].unique()):
    s = pf_calc(tdf[tdf['symbol'] == sym])
    if s:
        print(f"  {sym:12s} {s[0]:>4d} {s[1]:>5.0f}% {s[2]:>5.1f} {s[3]:>+7.1f}%")

# Compare with ask_pressure SHORT
print(f"\n{'='*60}")
print("  对比: 冻结做多 vs ask_pressure 做空")
print("="*60)

# Run ask_pressure short for same period
short_fn = factory.get('ask_pressure')
all_rows_short = []
for sym, df_sym in coins.items():
    df_sym = compute_regime(df_sym)
    df_sym['sig'] = short_fn(df_sym, threshold=0.3).values
    all_rows_short.append(df_sym)
merged_short = pd.concat(all_rows_short).sort_values('timestamp').reset_index(drop=True)

positions_s = {}; trades_s = []
for _, row in merged_short.iterrows():
    sym = row['symbol']; price = row['last_price']; t = row['timestamp']
    if sym in positions_s:
        pos = positions_s[sym]
        ret = (pos['entry_price'] - price) / pos['entry_price']
        hours = (t - pos['entry_time']) / pd.Timedelta(hours=1)
        exit_reason = None
        if ret >= 0.005: exit_reason = 'tp'
        elif ret <= -0.01: exit_reason = 'sl'
        elif hours >= 4: exit_reason = 'timeout'
        if exit_reason:
            exit_price = price * (1 + slip)
            actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
            trades_s.append({
                'symbol': sym, 'pnl_pct': actual_ret * 100, 'reason': exit_reason,
                'trend': pos['trend'], 'vol': pos['vol'],
            })
            del positions_s[sym]
    if sym not in positions_s and row['sig'] == 1:
        hour = t.hour + t.minute / 60.0
        if not (hour >= 22.0 or hour < 4.0): continue
        entry_price = price * (1 - slip)
        positions_s[sym] = {'entry_price': entry_price, 'entry_time': t, 'trend': row['trend'], 'vol': row['vol_regime']}
for sym in list(positions_s.keys()):
    pos = positions_s[sym]
    last_price = merged_short[merged_short['symbol'] == sym].iloc[-1]['last_price']
    exit_price = last_price * (1 + slip)
    actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
    trades_s.append({'symbol': sym, 'pnl_pct': actual_ret * 100, 'reason': 'end_of_data', 'trend': pos['trend'], 'vol': pos['vol']})

sdf = pd.DataFrame(trades_s)

# Side by side
print(f"\n  {'Regime':25s} {'LONG imb>0.5':>16s} {'SHORT ask<-0.3':>16s}")
print(f"  {'-'*60}")
for vol in ['normal', 'high_vol']:
    for trend in ['downtrend', 'ranging', 'uptrend']:
        l = pf_calc(tdf[(tdf['trend'] == trend) & (tdf['vol'] == vol)])
        s = pf_calc(sdf[(sdf['trend'] == trend) & (sdf['vol'] == vol)])
        label = f"{trend}_{vol}"
        l_str = f"PF{l[2]:.1f} PnL{l[3]:+.1f}%" if l else "  -"
        s_str = f"PF{s[2]:.1f} PnL{s[3]:+.1f}%" if s else "  -"
        print(f"  {label:25s} {l_str:>16s} {s_str:>16s}")
