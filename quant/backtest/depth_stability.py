"""
Depth Stability Analysis
========================
研究盘口深度的持续性 vs 快照值。
同样的 depth=5000，一种稳定20秒，一种 5000→200→8000→100，
它们完全不是同一个市场。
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

print(f"Data: {len(df)} rows, {df['symbol'].nunique()} symbols")
print(f"Range: {df['timestamp'].min()} ~ {df['timestamp'].max()}\n")


def compute_features(df_sym):
    df_sym = df_sym.copy()

    # Regime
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
    df_sym['vol_regime'] = 'normal'
    df_sym.loc[range_15m > vol_median * 2, 'vol_regime'] = 'high_vol'

    # Depth
    df_sym['total_depth'] = df_sym['bid_wall_20'] + df_sym['ask_wall_20']

    # Depth Stability: CV (coefficient of variation) over rolling windows
    # Window = 10 rows = 20 seconds
    for w in [5, 10, 30]:
        rolling_mean = df_sym['total_depth'].rolling(w, min_periods=3).mean()
        rolling_std = df_sym['total_depth'].rolling(w, min_periods=3).std()
        df_sym[f'depth_cv_{w}'] = rolling_std / (rolling_mean + 1e-10)

    # Depth trend: is depth increasing or decreasing?
    df_sym['depth_10s_ago'] = df_sym['total_depth'].shift(5)
    df_sym['depth_change'] = (df_sym['total_depth'] - df_sym['depth_10s_ago']) / (df_sym['depth_10s_ago'] + 1e-10)

    # Signal
    short_fn = factory.get('ask_pressure')
    df_sym['sig'] = short_fn(df_sym, threshold=0.3).values

    return df_sym


print("Computing features...")
feature_coins = {sym: compute_features(df_sym) for sym, df_sym in coins.items()}
all_rows = list(feature_coins.values())
merged = pd.concat(all_rows).sort_values('timestamp').reset_index(drop=True)


# Simulate trades with full feature capture
tp = 0.005; sl = 0.01; max_hold = 4.0; slip = 2.0 / 10000
positions = {}; trades = []

for _, row in merged.iterrows():
    sym = row['symbol']; price = row['last_price']; t = row['timestamp']

    if sym in positions:
        pos = positions[sym]
        ret = (pos['entry_price'] - price) / pos['entry_price']
        hours = (t - pos['entry_time']) / pd.Timedelta(hours=1)
        exit_reason = None
        if ret >= tp: exit_reason = 'tp'
        elif ret <= -sl: exit_reason = 'sl'
        elif hours >= max_hold: exit_reason = 'timeout'
        if exit_reason:
            exit_price = price * (1 + slip)
            actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
            trades.append({
                'pnl_pct': actual_ret * 100, 'reason': exit_reason,
                'depth': pos['depth'], 'vol': pos['vol'],
                'depth_cv_5': pos['cv5'], 'depth_cv_10': pos['cv10'], 'depth_cv_30': pos['cv30'],
                'depth_change': pos['depth_chg'],
                'trend': pos['trend'],
            })
            del positions[sym]

    if sym not in positions and row['sig'] == 1:
        hour = t.hour + t.minute / 60.0
        if not (hour >= 22.0 or hour < 4.0): continue
        entry_price = price * (1 - slip)
        positions[sym] = {
            'entry_price': entry_price, 'entry_time': t,
            'depth': row['total_depth'], 'vol': row['vol_regime'],
            'cv5': row['depth_cv_5'], 'cv10': row['depth_cv_10'], 'cv30': row['depth_cv_30'],
            'depth_chg': row['depth_change'], 'trend': row['trend'],
        }

for sym in list(positions.keys()):
    pos = positions[sym]
    last_price = merged[merged['symbol'] == sym].iloc[-1]['last_price']
    exit_price = last_price * (1 + slip)
    actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
    trades.append({
        'pnl_pct': actual_ret * 100, 'reason': 'end_of_data',
        'depth': pos['depth'], 'vol': pos['vol'],
        'depth_cv_5': pos['cv5'], 'depth_cv_10': pos['cv10'], 'depth_cv_30': pos['cv30'],
        'depth_change': pos['depth_chg'], 'trend': pos['trend'],
    })

tdf = pd.DataFrame(trades)
print(f"Trades: {len(tdf)}\n")


def pf_calc(sub):
    if len(sub) < 5: return None
    w = sub[sub['pnl_pct'] > 0]
    l = sub[sub['pnl_pct'] <= 0]
    wr = len(w) / len(sub) * 100
    pf = abs(w['pnl_pct'].sum()) / abs(l['pnl_pct'].sum()) if len(l) > 0 and l['pnl_pct'].sum() != 0 else 999
    pnl = sub['pnl_pct'].sum()
    return len(sub), round(wr, 1), round(pf, 2), round(pnl, 2)


# ============================================================
#  1. Depth CV 曲线
# ============================================================
print("=" * 65)
print("  DEPTH STABILITY: CV 曲线 (低CV = 稳定)")
print("=" * 65)

for cv_col, label in [('depth_cv_10', 'CV_10 (20s)'), ('depth_cv_30', 'CV_30 (60s)')]:
    valid = tdf.dropna(subset=[cv_col])
    if len(valid) < 20: continue

    # Quintile by CV
    valid = valid.copy()
    valid['cv_bin'] = pd.qcut(valid[cv_col], 5, labels=False, duplicates='drop') + 1

    print(f"\n  {label} quintile (low=stable, high=volatile):")
    print(f"  {'Bin':>4s} {'CV Range':>18s} {'#':>4s} {'WR%':>6s} {'PF':>6s} {'PnL':>8s}")
    print(f"  {'-'*48}")
    for b in sorted(valid['cv_bin'].unique()):
        sub = valid[valid['cv_bin'] == b]
        cv_min = sub[cv_col].min()
        cv_max = sub[cv_col].max()
        r = pf_calc(sub)
        if r:
            print(f"  {b:>4d} {cv_min:>8.3f}~{cv_max:>8.3f} {r[0]:>4d} {r[1]:>5.0f}% {r[2]:>5.1f} {r[3]:>+7.1f}%")


# ============================================================
#  2. Depth Stability x Volatility 矩阵
# ============================================================
print(f"\n{'='*65}")
print("  Depth Stability x Volatility")
print("=" * 65)

cv_median = tdf['depth_cv_10'].median()
tdf['depth_stable'] = tdf['depth_cv_10'] < cv_median

print(f"\n  CV_10 median: {cv_median:.3f}")
print(f"\n  {'':14s} {'Normal':>14s} {'High Vol':>14s}")
print(f"  {'-'*44}")
for stable in [True, False]:
    label = 'stable' if stable else 'volatile'
    row = f"  {label:12s}"
    for vol in ['normal', 'high_vol']:
        sub = tdf[(tdf['depth_stable'] == stable) & (tdf['vol'] == vol)]
        r = pf_calc(sub)
        if r:
            cell = f"{r[0]:3d} PF{r[2]:.1f}"
        else:
            cell = "  -"
        row += f" {cell:>14s}"
    print(row)


# ============================================================
#  3. Depth Stability x Depth Level 矩阵
# ============================================================
print(f"\n{'='*65}")
print("  Depth Stability x Depth Level")
print("=" * 65)

depth_median = tdf['depth'].median()

print(f"\n  {'':14s} {'Shallow':>14s} {'Deep':>14s}")
print(f"  {'-'*44}")
for stable in [True, False]:
    label = 'stable' if stable else 'volatile'
    row = f"  {label:12s}"
    for deep in [False, True]:
        sub = tdf[(tdf['depth_stable'] == stable) & ((tdf['depth'] > depth_median) == deep)]
        r = pf_calc(sub)
        if r:
            cell = f"{r[0]:3d} PF{r[2]:.1f}"
        else:
            cell = "  -"
        row += f" {cell:>14s}"
    print(row)


# ============================================================
#  4. Full 3D: Stability x Depth x Vol
# ============================================================
print(f"\n{'='*65}")
print("  Full 3D: Stability x Depth x Volatility")
print("=" * 65)

print(f"\n  {'':20s} {'Normal':>14s} {'High Vol':>14s}")
print(f"  {'-'*50}")
for stable in [True, False]:
    for deep in [False, True]:
        s_label = 'stable' if stable else 'volatile'
        d_label = 'deep' if deep else 'shallow'
        label = f"{s_label}_{d_label}"
        row = f"  {label:18s}"
        for vol in ['normal', 'high_vol']:
            sub = tdf[(tdf['depth_stable'] == stable) &
                       ((tdf['depth'] > depth_median) == deep) &
                       (tdf['vol'] == vol)]
            r = pf_calc(sub)
            if r:
                cell = f"{r[0]:3d} PF{r[2]:.1f}"
            else:
                cell = "  -"
            row += f" {cell:>14s}"
        print(row)


# ============================================================
#  5. TP vs SL: Stability comparison
# ============================================================
print(f"\n{'='*65}")
print("  TP vs SL: Depth Stability")
print("=" * 65)

tp_trades = tdf[tdf['reason'] == 'tp']
sl_trades = tdf[tdf['reason'] == 'sl']

for col, label in [('depth', 'Depth'), ('depth_cv_10', 'CV_10'), ('depth_cv_30', 'CV_30'), ('depth_change', 'Depth Change')]:
    tp_m = tp_trades[col].dropna().mean()
    sl_m = sl_trades[col].dropna().mean()
    diff_pct = abs(tp_m - sl_m) / (abs(tp_m) + 1e-10) * 100
    print(f"  {label:14s}: TP={tp_m:.4f} | SL={sl_m:.4f} | diff={diff_pct:.0f}%")


# ============================================================
#  6. Depth Change direction
# ============================================================
print(f"\n{'='*65}")
print("  Depth Change (10s): TP vs SL")
print("=" * 65)

tp_chg = tp_trades['depth_change'].dropna()
sl_chg = sl_trades['depth_change'].dropna()

print(f"  TP: depth change avg={tp_chg.mean()*100:+.2f}%")
print(f"  SL: depth change avg={sl_chg.mean()*100:+.2f}%")

# Is depth increasing or decreasing at entry?
for label, subset in [('TP', tp_trades), ('SL', sl_trades)]:
    increasing = (subset['depth_change'] > 0.05).sum()
    stable = ((subset['depth_change'] >= -0.05) & (subset['depth_change'] <= 0.05)).sum()
    decreasing = (subset['depth_change'] < -0.05).sum()
    total = len(subset.dropna(subset=['depth_change']))
    if total > 0:
        print(f"  {label}: increasing={increasing}({increasing/total*100:.0f}%) stable={stable}({stable/total*100:.0f}%) decreasing={decreasing}({decreasing/total*100:.0f}%)")
