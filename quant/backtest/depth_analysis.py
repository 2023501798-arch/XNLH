"""
Depth Sweet Spot + 四维分析
============================
1. depth 分位数 → PF/WR/AvgRet 曲线
2. depth x volatility x ask_pressure 三维矩阵
3. 找出真正的驱动因子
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

# Build features
def build(df_sym):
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
    df_sym['vol_regime'] = 'normal'
    df_sym.loc[range_15m > vol_median * 2, 'vol_regime'] = 'high_vol'
    df_sym['total_depth'] = df_sym['bid_wall_20'] + df_sym['ask_wall_20']
    short_fn = factory.get('ask_pressure')
    df_sym['sig'] = short_fn(df_sym, threshold=0.3).values
    return df_sym

feature_coins = {sym: build(df_sym) for sym, df_sym in coins.items()}

# Simulate trades
tp = 0.005; sl = 0.01; max_hold = 4.0; slip = 2.0 / 10000
all_rows = list(feature_coins.values())
merged = pd.concat(all_rows).sort_values('timestamp').reset_index(drop=True)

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
                'symbol': sym, 'pnl_pct': actual_ret * 100, 'reason': exit_reason,
                'depth': pos['depth'], 'vol_regime': pos['vol'],
                'imbalance': pos['imb'], 'trend': pos['trend'],
            })
            del positions[sym]
    if sym not in positions and row['sig'] == 1:
        hour = t.hour + t.minute / 60.0
        if not (hour >= 22.0 or hour < 4.0): continue
        entry_price = price * (1 - slip)
        positions[sym] = {
            'entry_price': entry_price, 'entry_time': t,
            'depth': row['total_depth'], 'vol': row['vol_regime'],
            'imb': row['imbalance'], 'trend': row['trend'],
        }

for sym in list(positions.keys()):
    pos = positions[sym]
    last_price = merged[merged['symbol'] == sym].iloc[-1]['last_price']
    exit_price = last_price * (1 + slip)
    actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
    trades.append({
        'symbol': sym, 'pnl_pct': actual_ret * 100, 'reason': 'end_of_data',
        'depth': pos['depth'], 'vol_regime': pos['vol'],
        'imbalance': pos['imb'], 'trend': pos['trend'],
    })

tdf = pd.DataFrame(trades)
print(f"Total trades: {len(tdf)}\n")

def pf_calc(sub):
    if len(sub) < 3: return None, None, None, None
    w = sub[sub['pnl_pct'] > 0]
    l = sub[sub['pnl_pct'] <= 0]
    wr = len(w) / len(sub) * 100
    pf = abs(w['pnl_pct'].sum()) / abs(l['pnl_pct'].sum()) if len(l) > 0 and l['pnl_pct'].sum() != 0 else 999
    pnl = sub['pnl_pct'].sum()
    return len(sub), round(wr, 1), round(pf, 2), round(pnl, 2)

# ============================================================
#  DEPTH CURVE: PF by depth quantile
# ============================================================
print("=" * 65)
print("  DEPTH SWEET SPOT 曲线")
print("=" * 65)

# Use percentiles instead of fixed quantiles for flexibility
for n_bins in [5, 10]:
    label = "Quintile" if n_bins == 5 else "Decile"
    tdf['depth_bin'] = pd.qcut(tdf['depth'], n_bins, labels=False, duplicates='drop') + 1

    print(f"\n  {label}:")
    print(f"  {'Bin':>4s} {'Depth Range':>18s} {'#':>4s} {'WR%':>6s} {'PF':>6s} {'PnL':>8s}")
    print(f"  {'-'*48}")
    for bin_val in sorted(tdf['depth_bin'].unique()):
        sub = tdf[tdf['depth_bin'] == bin_val]
        d_min = sub['depth'].min()
        d_max = sub['depth'].max()
        n, wr, pf, pnl = pf_calc(sub)
        if n:
            print(f"  {bin_val:>4d} {d_min:>8.0f}~{d_max:>8.0f} {n:>4d} {wr:>5.0f}% {pf:>5.1f} {pnl:>+7.1f}%")

# ============================================================
#  DEPTH x VOLATILITY x ASK_PRESSURE 三维分析
# ============================================================
print(f"\n{'='*65}")
print("  三维分析: Depth x Volatility x Imbalance")
print("=" * 65)

# Depth: low / mid / high
depth_33 = tdf['depth'].quantile(0.33)
depth_67 = tdf['depth'].quantile(0.67)
tdf['depth_regime'] = 'mid'
tdf.loc[tdf['depth'] < depth_33, 'depth_regime'] = 'shallow'
tdf.loc[tdf['depth'] > depth_67, 'depth_regime'] = 'deep'

# Imbalance: moderate / strong
tdf['imb_strength'] = 'moderate'
tdf.loc[tdf['imbalance'] < -0.5, 'imb_strength'] = 'strong'

# 3D matrix
print(f"\n  Depth x Volatility:")
print(f"  {'':14s} {'Normal':>14s} {'High Vol':>14s}")
print(f"  {'-'*44}")
for depth_r in ['shallow', 'mid', 'deep']:
    row = f"  {depth_r:12s}"
    for vol in ['normal', 'high_vol']:
        sub = tdf[(tdf['depth_regime'] == depth_r) & (tdf['vol_regime'] == vol)]
        n, wr, pf, pnl = pf_calc(sub)
        if n:
            cell = f"{n:3d} PF{pf:.1f}"
        else:
            cell = "  -"
        row += f" {cell:>14s}"
    print(row)

print(f"\n  Depth x Volatility PnL:")
print(f"  {'':14s} {'Normal':>14s} {'High Vol':>14s}")
print(f"  {'-'*44}")
for depth_r in ['shallow', 'mid', 'deep']:
    row = f"  {depth_r:12s}"
    for vol in ['normal', 'high_vol']:
        sub = tdf[(tdf['depth_regime'] == depth_r) & (tdf['vol_regime'] == vol)]
        n, wr, pf, pnl = pf_calc(sub)
        if n:
            cell = f"PnL={pnl:+.1f}%"
        else:
            cell = "  -"
        row += f" {cell:>14s}"
    print(row)

# Depth x Imbalance
print(f"\n  Depth x Imbalance:")
print(f"  {'':14s} {'Moderate':>14s} {'Strong(<-0.5)':>14s}")
print(f"  {'-'*44}")
for depth_r in ['shallow', 'mid', 'deep']:
    row = f"  {depth_r:12s}"
    for imb_s in ['moderate', 'strong']:
        sub = tdf[(tdf['depth_regime'] == depth_r) & (tdf['imb_strength'] == imb_s)]
        n, wr, pf, pnl = pf_calc(sub)
        if n:
            cell = f"{n:3d} PF{pf:.1f}"
        else:
            cell = "  -"
        row += f" {cell:>14s}"
    print(row)

# Full 3D
print(f"\n  Full 3D: Depth x Vol x Imbalance")
print(f"  {'':20s} {'Normal+Mod':>12s} {'Normal+Strong':>14s} {'HiVol+Mod':>12s} {'HiVol+Strong':>14s}")
print(f"  {'-'*75}")
for depth_r in ['shallow', 'mid', 'deep']:
    row = f"  {depth_r:18s}"
    for vol in ['normal', 'high_vol']:
        for imb_s in ['moderate', 'strong']:
            sub = tdf[(tdf['depth_regime'] == depth_r) &
                       (tdf['vol_regime'] == vol) &
                       (tdf['imb_strength'] == imb_s)]
            n, wr, pf, pnl = pf_calc(sub)
            if n:
                cell = f"{n:2d} PF{pf:.1f}"
            else:
                cell = " -"
            row += f" {cell:>14s}"
    print(row)

# ============================================================
#  WHO IS THE MAIN CHARACTER?
# ============================================================
print(f"\n{'='*65}")
print("  谁是主角？")
print("=" * 65)

# Compare: depth alone vs vol alone vs imb alone
for feat, bins, labels in [
    ('depth', [0, depth_33, depth_67, tdf['depth'].max()+1], ['shallow', 'mid', 'deep']),
    ('vol_regime', None, ['normal', 'high_vol']),
]:
    print(f"\n  {feat}:")
    if bins:
        tdf['_bin'] = pd.cut(tdf[feat], bins=bins, labels=labels)
    else:
        tdf['_bin'] = tdf[feat]
    for label in labels:
        sub = tdf[tdf['_bin'] == label]
        n, wr, pf, pnl = pf_calc(sub)
        if n:
            print(f"    {label:12s}: {n:4d} trades | WR={wr:.0f}% | PF={pf:.2f} | PnL={pnl:+.1f}%")

# Winner combination
print(f"\n  最佳组合:")
best = []
for depth_r in ['shallow', 'mid', 'deep']:
    for vol in ['normal', 'high_vol']:
        sub = tdf[(tdf['depth_regime'] == depth_r) & (tdf['vol_regime'] == vol)]
        n, wr, pf, pnl = pf_calc(sub)
        if n and n >= 10:
            best.append((depth_r, vol, n, wr, pf, pnl))
best.sort(key=lambda x: x[4], reverse=True)
print(f"  {'Depth':12s} {'Vol':12s} {'#':>4s} {'WR%':>6s} {'PF':>6s} {'PnL':>8s}")
print(f"  {'-'*50}")
for d, v, n, wr, pf, pnl in best:
    print(f"  {d:12s} {v:12s} {n:>4d} {wr:>5.0f}% {pf:>5.1f} {pnl:>+7.1f}%")
