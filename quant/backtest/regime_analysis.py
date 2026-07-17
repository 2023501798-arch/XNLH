"""
Regime 标签 + 盘口 Alpha 稳定性分析
====================================
从 orderbook.db 提取市场状态标签，分析 ask_pressure<-0.3 在不同 regime 下的表现。
"""
import sys
sys.path.insert(0, '/opt/xnlh/quant/backtest')
import ob_signals
ob_signals.DB_PATH = '/opt/xnlh/data/orderbook.db'

from ob_signals import SignalFactory, load_orderbook, split_by_symbol
import pandas as pd
import numpy as np

# Load all data
df = load_orderbook()
print(f"Total data: {len(df)} rows, {df['symbol'].nunique()} symbols")
print(f"Range: {df['timestamp'].min()} ~ {df['timestamp'].max()}\n")

coins = split_by_symbol(df)

# === Step 1: Build Regime Labels ===
def compute_regime(df_sym):
    """为单个标的计算 regime 标签。"""
    df_sym = df_sym.copy()

    # Price trend: 15min return
    df_sym['price_15m_ago'] = df_sym['last_price'].shift(450)  # 450 * 2s = 15min
    df_sym['ret_15m'] = (df_sym['last_price'] - df_sym['price_15m_ago']) / df_sym['price_15m_ago']

    # Price trend: 30min return
    df_sym['price_30m_ago'] = df_sym['last_price'].shift(900)
    df_sym['ret_30m'] = (df_sym['last_price'] - df_sym['price_30m_ago']) / df_sym['price_30m_ago']

    # Volatility: 15min high-low range
    df_sym['high_15m'] = df_sym['last_price'].rolling(450, min_periods=50).max()
    df_sym['low_15m'] = df_sym['last_price'].rolling(450, min_periods=50).min()
    df_sym['range_15m'] = (df_sym['high_15m'] - df_sym['low_15m']) / df_sym['last_price']

    # Imbalance volatility: 15min std of imbalance
    df_sym['imb_vol_15m'] = df_sym['imbalance'].rolling(450, min_periods=50).std()

    # Regime labels
    # Trend: based on 15min return
    df_sym['trend'] = 'ranging'
    df_sym.loc[df_sym['ret_15m'] > 0.003, 'trend'] = 'uptrend'   # >0.3% in 15min
    df_sym.loc[df_sym['ret_15m'] < -0.003, 'trend'] = 'downtrend' # <-0.3% in 15min

    # Volatility regime
    vol_median = df_sym['range_15m'].median()
    df_sym['vol_regime'] = 'normal'
    df_sym.loc[df_sym['range_15m'] > vol_median * 2, 'vol_regime'] = 'high_vol'
    df_sym.loc[df_sym['range_15m'] < vol_median * 0.5, 'vol_regime'] = 'low_vol'

    # Session (Beijing time)
    hour = df_sym['timestamp'].dt.hour
    df_sym['session'] = 'other'
    df_sym.loc[(hour >= 8) & (hour < 15), 'session'] = 'asian'
    df_sym.loc[(hour >= 15) & (hour < 22), 'session'] = 'european'
    df_sym.loc[(hour >= 22) | (hour < 4), 'session'] = 'us'

    return df_sym

# Apply regime to all coins
regime_coins = {}
for sym, df_sym in coins.items():
    regime_coins[sym] = compute_regime(df_sym)

merged = pd.concat(regime_coins.values()).sort_values('timestamp').reset_index(drop=True)

# === Step 2: Generate signals ===
factory = SignalFactory()
short_fn = factory.get('ask_pressure')

all_rows = []
for sym, df_sym in regime_coins.items():
    df_sym = df_sym.copy()
    df_sym['sig'] = short_fn(df_sym, threshold=0.3).values
    all_rows.append(df_sym)

merged = pd.concat(all_rows).sort_values('timestamp').reset_index(drop=True)

# === Step 3: Simulate trades per regime ===
tp = 0.005
sl = 0.01
max_hold = 4.0
slip = 2.0 / 10000

def sim_trades_with_regime(df_all):
    """Simulate trades, record regime at entry."""
    trades = []
    positions = {}

    for _, row in df_all.iterrows():
        sym = row['symbol']
        price = row['last_price']
        t = row['timestamp']

        # Exit check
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
                pnl_pct = actual_ret * 100
                trades.append({
                    'symbol': sym, 'pnl_pct': pnl_pct, 'reason': exit_reason,
                    'trend': pos['trend'], 'vol_regime': pos['vol_regime'],
                    'session': pos['session'], 'imb_at_entry': pos['imb'],
                })
                del positions[sym]

        # Entry check
        if sym not in positions and row['sig'] == 1:
            hour = t.hour + t.minute / 60.0
            if not (hour >= 22.0 or hour < 4.0):
                continue
            entry_price = price * (1 - slip)
            positions[sym] = {
                'entry_price': entry_price,
                'entry_time': t,
                'trend': row['trend'],
                'vol_regime': row['vol_regime'],
                'session': row['session'],
                'imb': row['imbalance'],
            }

    # Close remaining
    for sym in list(positions.keys()):
        pos = positions[sym]
        last_price = df_all[df_all['symbol'] == sym].iloc[-1]['last_price']
        exit_price = last_price * (1 + slip)
        actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
        trades.append({
            'symbol': sym, 'pnl_pct': actual_ret * 100, 'reason': 'end_of_data',
            'trend': pos['trend'], 'vol_regime': pos['vol_regime'],
            'session': pos['session'], 'imb_at_entry': pos['imb'],
        })

    return trades

trades = sim_trades_with_regime(merged)

# === Step 4: Analyze by Regime ===
print("=" * 65)
print("  ask_pressure<-0.3 按 Regime 分析")
print("=" * 65)

def print_regime_stats(trades, group_col, label):
    print(f"\n--- {label} ---")
    for val in sorted(set(t[group_col] for t in trades)):
        subset = [t for t in trades if t[group_col] == val]
        if len(subset) < 3:
            continue
        wins = [t for t in subset if t['pnl_pct'] > 0]
        losses = [t for t in subset if t['pnl_pct'] <= 0]
        wr = len(wins) / len(subset) * 100
        pf = abs(sum(t['pnl_pct'] for t in wins)) / abs(sum(t['pnl_pct'] for t in losses)) if losses and sum(t['pnl_pct'] for t in losses) != 0 else 999
        pnl = sum(t['pnl_pct'] for t in subset)
        print(f"  {val:12s}: {len(subset):4d} trades | WR={wr:.1f}% | PF={pf:.2f} | PnL={pnl:+.2f}%")

print_regime_stats(trades, 'trend', '趋势 Regime')
print_regime_stats(trades, 'vol_regime', '波动率 Regime')
print_regime_stats(trades, 'session', '时段')

# Per-symbol per-trend
print(f"\n--- 各标的 x 趋势 ---")
print(f"{'Symbol':12s} {'Trend':10s} {'#':>4} {'WR%':>6} {'PF':>6} {'PnL':>8}")
print("-" * 52)
for sym in sorted(set(t['symbol'] for t in trades)):
    for trend in ['downtrend', 'ranging', 'uptrend']:
        subset = [t for t in trades if t['symbol'] == sym and t['trend'] == trend]
        if len(subset) < 2:
            continue
        wins = [t for t in subset if t['pnl_pct'] > 0]
        losses = [t for t in subset if t['pnl_pct'] <= 0]
        wr = len(wins) / len(subset) * 100
        pf = abs(sum(t['pnl_pct'] for t in wins)) / abs(sum(t['pnl_pct'] for t in losses)) if losses and sum(t['pnl_pct'] for t in losses) != 0 else 999
        pnl = sum(t['pnl_pct'] for t in subset)
        print(f"  {sym:12s} {trend:10s} {len(subset):>4} {wr:>5.0f}% {pf:>5.2f} {pnl:>+7.2f}%")

# Day-by-day breakdown
print(f"\n--- 按日期 ---")
for t_date in sorted(set(str(t.get('entry_time', ''))[:10] for t in trades)):
    subset = [t for t in trades if str(t.get('entry_time', ''))[:10] == t_date]
    if len(subset) < 3:
        continue
    wins = [t for t in subset if t['pnl_pct'] > 0]
    losses = [t for t in subset if t['pnl_pct'] <= 0]
    wr = len(wins) / len(subset) * 100
    pf = abs(sum(t['pnl_pct'] for t in wins)) / abs(sum(t['pnl_pct'] for t in losses)) if losses and sum(t['pnl_pct'] for t in losses) != 0 else 999
    pnl = sum(t['pnl_pct'] for t in subset)
    print(f"  {t_date}: {len(subset):4d} trades | WR={wr:.1f}% | PF={pf:.2f} | PnL={pnl:+.2f}%")
