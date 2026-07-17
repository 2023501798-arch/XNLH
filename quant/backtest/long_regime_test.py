"""
做多因子 x Regime 全量测试
==========================
测试所有做多信号在不同 Trend x Volatility 下的表现。
然后跟做空因子对比，为 Alpha Selector 提供数据。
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
    return df_sym


def sim_long_trades(df_all, sig_col='sig'):
    """模拟做多交易。TP 1%, SL 0.5%, Hold 4h。"""
    tp = 0.01
    sl = 0.005
    max_hold = 4.0
    slip = 2.0 / 10000

    positions = {}
    trades = []

    for _, row in df_all.iterrows():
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
                    'symbol': sym, 'pnl_pct': actual_ret * 100,
                    'trend': pos['trend'], 'vol': pos['vol'], 'regime': pos['regime'],
                    'reason': exit_reason,
                })
                del positions[sym]

        # Entry
        if sym not in positions and row[sig_col] == 1:
            hour = t.hour + t.minute / 60.0
            if not (hour >= 22.0 or hour < 4.0):
                continue
            entry_price = price * (1 + slip)
            positions[sym] = {
                'entry_price': entry_price, 'entry_time': t,
                'trend': row['trend'], 'vol': row['vol_regime'],
                'regime': row['trend'] + '_' + row['vol_regime'],
            }

    # Close remaining
    for sym in list(positions.keys()):
        pos = positions[sym]
        last_price = df_all[df_all['symbol'] == sym].iloc[-1]['last_price']
        exit_price = last_price * (1 - slip)
        actual_ret = (exit_price - pos['entry_price']) / pos['entry_price']
        trades.append({
            'symbol': sym, 'pnl_pct': actual_ret * 100,
            'trend': pos['trend'], 'vol': pos['vol'], 'regime': pos['regime'],
            'reason': 'end_of_data',
        })

    return trades


def stats(subset):
    if len(subset) < 3:
        return None
    wins = [t for t in subset if t['pnl_pct'] > 0]
    losses = [t for t in subset if t['pnl_pct'] <= 0]
    wr = len(wins) / len(subset) * 100
    pf = abs(sum(t['pnl_pct'] for t in wins)) / abs(sum(t['pnl_pct'] for t in losses)) \
        if losses and sum(t['pnl_pct'] for t in losses) != 0 else 999
    pnl = sum(t['pnl_pct'] for t in subset)
    return len(subset), round(wr, 1), round(pf, 2), round(pnl, 2)


# Prepare regime data
regime_coins = {sym: compute_regime(df_sym) for sym, df_sym in coins.items()}

# Define long signals to test
long_signals = [
    ('imb_short', {'threshold': 0.5}, 'imb>0.5 动量做多'),
    ('imb_short', {'threshold': 0.7}, 'imb>0.7 强动量做多'),
    ('imb_long', {'threshold': -0.5}, 'imb<-0.5 均值回归做多'),
    ('imb_long', {'threshold': -0.7}, 'imb<-0.7 极端均值回归'),
]

# Also test wall_dominance long (need custom call)
# wall_dominance uses direction param, not threshold

print("=" * 70)
print("  做多因子 x Regime 全量测试")
print("  LONG: TP 1% | SL 0.5% | Hold 4h | US hours")
print("=" * 70)

for sig_name, params, label in long_signals:
    # Generate signals
    signal_fn = factory.get(sig_name)
    all_rows = []
    for sym, df_sym in regime_coins.items():
        df_sym = df_sym.copy()
        df_sym['sig'] = signal_fn(df_sym, **params).values
        all_rows.append(df_sym)

    merged = pd.concat(all_rows).sort_values('timestamp').reset_index(drop=True)
    trades = sim_long_trades(merged)

    if not trades:
        print(f"\n  {label}: 0 trades")
        continue

    total = stats(trades)
    print(f"\n--- {label} ---")
    print(f"  Total: {total[0]} trades | WR={total[1]}% | PF={total[2]} | PnL={total[3]:+.2f}%")

    # 2D Matrix
    print(f"\n  {'':14s} {'Normal':>14s} {'High Vol':>14s} {'Low Vol':>14s}")
    print(f"  {'-'*60}")
    for trend in ['downtrend', 'ranging', 'uptrend']:
        row = f"  {trend:12s}"
        for vol in ['normal', 'high_vol', 'low_vol']:
            s = stats([t for t in trades if t['trend'] == trend and t['vol'] == vol])
            if s:
                cell = f"{s[0]:3d} | PF{s[2]:.1f}"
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
            s = stats([t for t in trades if t['trend'] == trend and t['vol'] == vol])
            if s:
                cell = f"PnL={s[3]:+.1f}%"
            else:
                cell = "  -"
            row += f" {cell:>14s}"
        print(row)

# === Summary: best long signal per regime ===
print(f"\n{'='*70}")
print("  各 Regime 下最佳做多因子")
print(f"{'='*70}")

# Re-run all signals to collect best per regime
all_signal_results = {}
for sig_name, params, label in long_signals:
    signal_fn = factory.get(sig_name)
    all_rows = []
    for sym, df_sym in regime_coins.items():
        df_sym = df_sym.copy()
        df_sym['sig'] = signal_fn(df_sym, **params).values
        all_rows.append(df_sym)
    merged = pd.concat(all_rows).sort_values('timestamp').reset_index(drop=True)
    trades = sim_long_trades(merged)
    all_signal_results[label] = trades

print(f"\n  {'Regime':25s} {'Best Signal':20s} {'#':>4} {'PF':>6} {'PnL':>8}")
print(f"  {'-'*65}")
for trend in ['downtrend', 'ranging', 'uptrend']:
    for vol in ['normal', 'high_vol']:
        best_label = None
        best_pf = -1
        best_stats = None
        for label, trades in all_signal_results.items():
            s = stats([t for t in trades if t['trend'] == trend and t['vol'] == vol])
            if s and s[2] > best_pf:
                best_pf = s[2]
                best_label = label
                best_stats = s
        if best_stats:
            print(f"  {trend+'_'+vol:25s} {best_label:20s} {best_stats[0]:>4} {best_stats[2]:>5.1f} {best_stats[3]:>+7.1f}%")
