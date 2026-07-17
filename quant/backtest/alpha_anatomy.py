"""
Alpha Anatomy: ask_pressure<-0.3 完整解剖
==========================================
七层分析：Trade → Signal → Market → Orderbook → Temporal → CrossAsset → Explainability
"""
import sys, json
sys.path.insert(0, '/opt/xnlh/quant/backtest')
import ob_signals
ob_signals.DB_PATH = '/opt/xnlh/data/orderbook.db'

from ob_signals import SignalFactory, load_orderbook, split_by_symbol
import pandas as pd
import numpy as np
import sqlite3

# ============================================================
#  Load Data
# ============================================================
print("Loading orderbook data...")
df = load_orderbook()
coins = split_by_symbol(df)
print(f"Orderbook: {len(df)} rows, {df['symbol'].nunique()} symbols")

# Load ws data for OI/Funding
print("Loading OI & Funding...")
db_ws = sqlite3.connect('/opt/xnlh/data/ws_realtime.db', timeout=10)
oi = pd.read_sql('SELECT ts, symbol, oi FROM open_interest ORDER BY ts', db_ws)
oi['ts'] = pd.to_datetime(oi['ts'])
oi['sym'] = oi['symbol'].str.replace('-USDT-SWAP', '/USDT:USDT')

fr = pd.read_sql('SELECT ts, symbol, rate FROM funding_rate ORDER BY ts', db_ws)
fr['ts'] = pd.to_datetime(fr['ts'])
fr['sym'] = fr['symbol'].str.replace('-USDT-SWAP', '/USDT:USDT')
fr['rate'] = pd.to_numeric(fr['rate'], errors='coerce')
db_ws.close()

# ============================================================
#  Build Regime + Signals
# ============================================================
print("Computing regime & signals...")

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
    df_sym['range_15m'] = range_15m
    df_sym['vol_regime'] = 'normal'
    df_sym.loc[range_15m > vol_median * 2, 'vol_regime'] = 'high_vol'
    df_sym.loc[range_15m < vol_median * 0.5, 'vol_regime'] = 'low_vol'

    # Wall ratio
    df_sym['wall_ratio'] = df_sym['ask_wall_20'] / (df_sym['bid_wall_20'] + 1e-10)

    # Depth (bid+ask wall total)
    df_sym['total_depth'] = df_sym['bid_wall_20'] + df_sym['ask_wall_20']

    # Signal
    factory = SignalFactory()
    short_fn = factory.get('ask_pressure')
    df_sym['sig'] = short_fn(df_sym, threshold=0.3).values

    return df_sym

feature_coins = {sym: compute_features(df_sym) for sym, df_sym in coins.items()}

# ============================================================
#  Simulate Trades with Full Feature Capture
# ============================================================
print("Simulating trades...")

tp = 0.005
sl = 0.01
max_hold = 4.0
slip = 2.0 / 10000

all_rows = []
for sym, df_sym in feature_coins.items():
    all_rows.append(df_sym)
merged = pd.concat(all_rows).sort_values('timestamp').reset_index(drop=True)

positions = {}
trades = []

for _, row in merged.iterrows():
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

            # Compute max drawdown during trade
            trade_data = merged[(merged['symbol'] == sym) &
                                (merged['timestamp'] >= pos['entry_time']) &
                                (merged['timestamp'] <= t)]
            if len(trade_data) > 1:
                if 'short' == 'short':
                    max_favorable = (pos['entry_price'] - trade_data['last_price'].min()) / pos['entry_price']
                    max_adverse = (trade_data['last_price'].max() - pos['entry_price']) / pos['entry_price']
                else:
                    max_favorable = (trade_data['last_price'].max() - pos['entry_price']) / pos['entry_price']
                    max_adverse = (pos['entry_price'] - trade_data['last_price'].min()) / pos['entry_price']
            else:
                max_favorable = actual_ret
                max_adverse = 0

            trade_record = {
                'symbol': sym,
                'pnl_pct': actual_ret * 100,
                'reason': exit_reason,
                'hours': hours,
                'entry_time': str(pos['entry_time'])[:19],
                'exit_time': str(t)[:19],
                'entry_price': pos['entry_price'],
                'max_favorable': max_favorable * 100,
                'max_adverse': max_adverse * 100,
                # Signal level features at entry
                'imbalance': pos['imbalance'],
                'spread': pos['spread'],
                'wall_ratio': pos['wall_ratio'],
                'bid_wall': pos['bid_wall'],
                'ask_wall': pos['ask_wall'],
                'total_depth': pos['total_depth'],
                'ret_15m': pos['ret_15m'],
                'range_15m': pos['range_15m'],
                'trend': pos['trend'],
                'vol_regime': pos['vol_regime'],
                'hour': pos['hour'],
            }
            trades.append(trade_record)
            del positions[sym]

    # Entry
    if sym not in positions and row['sig'] == 1:
        hour = t.hour + t.minute / 60.0
        if not (hour >= 22.0 or hour < 4.0):
            continue
        entry_price = price * (1 - slip)
        positions[sym] = {
            'entry_price': entry_price, 'entry_time': t,
            'imbalance': row['imbalance'],
            'spread': row['spread'],
            'wall_ratio': row['wall_ratio'],
            'bid_wall': row['bid_wall_20'],
            'ask_wall': row['ask_wall_20'],
            'total_depth': row['bid_wall_20'] + row['ask_wall_20'],
            'ret_15m': row['ret_15m'],
            'range_15m': row['range_15m'],
            'trend': row['trend'],
            'vol_regime': row['vol_regime'],
            'hour': hour,
        }

# Close remaining
for sym in list(positions.keys()):
    pos = positions[sym]
    last_price = merged[merged['symbol'] == sym].iloc[-1]['last_price']
    exit_price = last_price * (1 + slip)
    actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
    trades.append({
        'symbol': sym, 'pnl_pct': actual_ret * 100, 'reason': 'end_of_data',
        'hours': 0, 'entry_time': str(pos['entry_time'])[:19], 'exit_time': '',
        'entry_price': pos['entry_price'],
        'max_favorable': 0, 'max_adverse': 0,
        'imbalance': pos['imbalance'], 'spread': pos['spread'],
        'wall_ratio': pos['wall_ratio'], 'bid_wall': pos['bid_wall'],
        'ask_wall': pos['ask_wall'], 'total_depth': pos['total_depth'],
        'ret_15m': pos['ret_15m'], 'range_15m': pos['range_15m'],
        'trend': pos['trend'], 'vol_regime': pos['vol_regime'],
        'hour': pos['hour'],
    })

tdf = pd.DataFrame(trades)
print(f"Total trades: {len(tdf)}\n")

# ============================================================
#  LAYER 1: Trade Summary
# ============================================================
print("=" * 65)
print("  LAYER 1: Trade Summary")
print("=" * 65)

for reason in ['tp', 'sl', 'timeout', 'end_of_data']:
    sub = tdf[tdf['reason'] == reason]
    if len(sub) == 0:
        continue
    print(f"\n  {reason.upper():12s}: {len(sub):4d} trades ({len(sub)/len(tdf)*100:.0f}%)")
    print(f"    Avg Return:   {sub['pnl_pct'].mean():+.3f}%")
    print(f"    Avg Hold:     {sub['hours'].mean():.2f}h")
    print(f"    Avg Max Fav:  {sub['max_favorable'].mean():+.3f}%")
    print(f"    Avg Max Adv:  {sub['max_adverse'].mean():+.3f}%")

# ============================================================
#  LAYER 2: Signal Level — TP vs SL feature comparison
# ============================================================
print(f"\n{'='*65}")
print("  LAYER 2: Signal Level — TP vs SL")
print("=" * 65)

tp_trades = tdf[tdf['reason'] == 'tp']
sl_trades = tdf[tdf['reason'] == 'sl']

features = ['imbalance', 'spread', 'wall_ratio', 'bid_wall', 'ask_wall',
            'total_depth', 'ret_15m', 'range_15m']

print(f"\n  {'Feature':14s} {'TP mean':>10s} {'SL mean':>10s} {'Diff':>10s} {'Signal?':>8s}")
print(f"  {'-'*55}")
for feat in features:
    tp_mean = tp_trades[feat].mean()
    sl_mean = sl_trades[feat].mean()
    diff = tp_mean - sl_mean
    # Determine if the difference is meaningful
    signal = ''
    if abs(diff) > abs(tp_mean) * 0.2 and abs(diff) > 0.001:
        signal = '***' if abs(diff) > abs(tp_mean) * 0.5 else '**'
    print(f"  {feat:14s} {tp_mean:>10.4f} {sl_mean:>10.4f} {diff:>+10.4f} {signal:>8s}")

# ============================================================
#  LAYER 3: Market Level — OI/Funding at entry
# ============================================================
print(f"\n{'='*65}")
print("  LAYER 3: Market Level — OI & Funding at entry")
print("=" * 65)

# Merge OI/Funding with trade entry times
for sym_name in tdf['symbol'].unique():
    sym_trades = tdf[tdf['symbol'] == sym_name].copy()
    sym_oi = oi[oi['sym'] == sym_name].sort_values('ts')
    sym_fr = fr[fr['sym'] == sym_name].sort_values('ts')

    if len(sym_oi) > 0 and len(sym_trades) > 0:
        sym_trades = sym_trades.copy()
        sym_trades['entry_ts'] = pd.to_datetime(sym_trades['entry_time'])
        oi_renamed = sym_oi[['ts', 'oi']].rename(columns={'ts': 'oi_ts', 'oi': 'oi_val'})
        merged_oi = pd.merge_asof(sym_trades.sort_values('entry_ts'),
                                   oi_renamed.sort_values('oi_ts'),
                                   left_on='entry_ts', right_on='oi_ts', direction='nearest',
                                   tolerance=pd.Timedelta('10min'))
        tdf.loc[tdf['symbol'] == sym_name, 'oi_at_entry'] = merged_oi['oi_val'].values

    if len(sym_fr) > 0 and len(sym_trades) > 0:
        sym_trades = sym_trades.copy()
        sym_trades['entry_ts'] = pd.to_datetime(sym_trades['entry_time'])
        fr_renamed = sym_fr[['ts', 'rate']].rename(columns={'ts': 'fr_ts', 'rate': 'fr_val'})
        merged_fr = pd.merge_asof(sym_trades.sort_values('entry_ts'),
                                   fr_renamed.sort_values('fr_ts'),
                                   left_on='entry_ts', right_on='fr_ts', direction='nearest',
                                   tolerance=pd.Timedelta('30min'))
        tdf.loc[tdf['symbol'] == sym_name, 'funding_at_entry'] = merged_fr['fr_val'].values

# OI comparison
tp_oi = tdf[tdf['reason'] == 'tp']['oi_at_entry'].dropna()
sl_oi = tdf[tdf['reason'] == 'sl']['oi_at_entry'].dropna()
if len(tp_oi) > 3 and len(sl_oi) > 3:
    print(f"\n  OI at entry:")
    print(f"    TP mean: {tp_oi.mean():.2f}")
    print(f"    SL mean: {sl_oi.mean():.2f}")

# Funding comparison
tp_fr = tdf[tdf['reason'] == 'tp']['funding_at_entry'].dropna()
sl_fr = tdf[tdf['reason'] == 'sl']['funding_at_entry'].dropna()
if len(tp_fr) > 3 and len(sl_fr) > 3:
    print(f"\n  Funding at entry:")
    print(f"    TP mean: {tp_fr.mean()*100:.4f}%")
    print(f"    SL mean: {sl_fr.mean()*100:.4f}%")

# ============================================================
#  LAYER 4: Time Analysis
# ============================================================
print(f"\n{'='*65}")
print("  LAYER 4: Time Analysis")
print("=" * 65)

print(f"\n  {'Hour':>6s} {'#':>4s} {'WR%':>6s} {'PF':>6s} {'PnL':>8s}")
print(f"  {'-'*32}")
for h in sorted(tdf['hour'].unique()):
    sub = tdf[tdf['hour'] == h]
    if len(sub) < 3:
        continue
    wins = sub[sub['pnl_pct'] > 0]
    losses = sub[sub['pnl_pct'] <= 0]
    wr = len(wins) / len(sub) * 100
    pf = abs(wins['pnl_pct'].sum()) / abs(losses['pnl_pct'].sum()) if len(losses) > 0 and losses['pnl_pct'].sum() != 0 else 999
    print(f"  {h:>5.0f}h {len(sub):>4d} {wr:>5.0f}% {pf:>5.1f} {sub['pnl_pct'].sum():>+7.1f}%")

# ============================================================
#  LAYER 5: Cross Asset
# ============================================================
print(f"\n{'='*65}")
print("  LAYER 5: Cross Asset")
print("=" * 65)

print(f"\n  {'Symbol':12s} {'#':>4s} {'WR%':>6s} {'PF':>6s} {'PnL':>8s} {'AvgImb':>8s} {'AvgSprd':>8s}")
print(f"  {'-'*58}")
for sym in sorted(tdf['symbol'].unique()):
    sub = tdf[tdf['symbol'] == sym]
    if len(sub) < 2:
        continue
    wins = sub[sub['pnl_pct'] > 0]
    losses = sub[sub['pnl_pct'] <= 0]
    wr = len(wins) / len(sub) * 100
    pf = abs(wins['pnl_pct'].sum()) / abs(losses['pnl_pct'].sum()) if len(losses) > 0 and losses['pnl_pct'].sum() != 0 else 999
    print(f"  {sym:12s} {len(sub):>4d} {wr:>5.0f}% {pf:>5.1f} {sub['pnl_pct'].sum():>+7.1f}% {sub['imbalance'].mean():>+7.3f} {sub['spread'].mean():>8.5f}")

# ============================================================
#  LAYER 6: Top 20% vs Bottom 20%
# ============================================================
print(f"\n{'='*65}")
print("  LAYER 6: Top 20% vs Bottom 20%")
print("=" * 65)

tdf_sorted = tdf.sort_values('pnl_pct')
n = len(tdf_sorted)
top20 = tdf_sorted.iloc[int(n*0.8):]
bottom20 = tdf_sorted.iloc[:int(n*0.2)]
middle = tdf_sorted.iloc[int(n*0.2):int(n*0.8)]

print(f"\n  {'Feature':14s} {'Top20%':>10s} {'Middle':>10s} {'Bot20%':>10s}")
print(f"  {'-'*48}")
for feat in features:
    t = top20[feat].mean()
    m = middle[feat].mean()
    b = bottom20[feat].mean()
    print(f"  {feat:14s} {t:>10.4f} {m:>10.4f} {b:>10.4f}")

# ============================================================
#  LAYER 7: Explainability
# ============================================================
print(f"\n{'='*65}")
print("  LAYER 7: Explainability")
print("=" * 65)

# Find the most differentiating features
diffs = {}
for feat in features:
    tp_m = tp_trades[feat].mean()
    sl_m = sl_trades[feat].mean()
    if abs(tp_m) > 1e-10:
        diffs[feat] = abs(tp_m - sl_m) / abs(tp_m)

sorted_diffs = sorted(diffs.items(), key=lambda x: x[1], reverse=True)

print(f"\n  Top differentiating features (TP vs SL):")
for feat, ratio in sorted_diffs[:5]:
    tp_m = tp_trades[feat].mean()
    sl_m = sl_trades[feat].mean()
    direction = "higher" if tp_m > sl_m else "lower"
    print(f"    {feat}: TP {direction} ({tp_m:.4f} vs {sl_m:.4f}, diff {ratio*100:.0f}%)")

# Regime breakdown
print(f"\n  Regime performance:")
for vol in ['normal', 'high_vol']:
    sub = tdf[tdf['vol_regime'] == vol]
    if len(sub) < 3:
        continue
    wins = sub[sub['pnl_pct'] > 0]
    losses = sub[sub['pnl_pct'] <= 0]
    wr = len(wins) / len(sub) * 100
    pf = abs(wins['pnl_pct'].sum()) / abs(losses['pnl_pct'].sum()) if len(losses) > 0 and losses['pnl_pct'].sum() != 0 else 999
    print(f"    {vol:12s}: {len(sub)} trades, WR={wr:.0f}%, PF={pf:.2f}, PnL={sub['pnl_pct'].sum():+.1f}%")

# Final explanation
print(f"\n  ── Alpha Explanation ──")
print(f"  ask_pressure<-0.3 captures:")
normal_sub = tdf[tdf['vol_regime'] == 'normal']
high_vol_sub = tdf[tdf['vol_regime'] == 'high_vol']
if len(normal_sub) > 3 and len(high_vol_sub) > 3:
    n_pf = abs(normal_sub[normal_sub['pnl_pct']>0]['pnl_pct'].sum()) / abs(normal_sub[normal_sub['pnl_pct']<=0]['pnl_pct'].sum()) if len(normal_sub[normal_sub['pnl_pct']<=0]) > 0 else 999
    h_pf = abs(high_vol_sub[high_vol_sub['pnl_pct']>0]['pnl_pct'].sum()) / abs(high_vol_sub[high_vol_sub['pnl_pct']<=0]['pnl_pct'].sum()) if len(high_vol_sub[high_vol_sub['pnl_pct']<=0]) > 0 else 999
    print(f"  - Normal vol: PF {n_pf:.2f} (persistent selling pressure + stable liquidity)")
    print(f"  - High vol:   PF {h_pf:.2f} (volatile = unreliable)")

print(f"\n  Candidate filters to investigate:")
for feat, ratio in sorted_diffs[:3]:
    tp_m = tp_trades[feat].mean()
    sl_m = sl_trades[feat].mean()
    if tp_m > sl_m:
        print(f"    - {feat} > {sl_m:.4f} (TP avg)")
    else:
        print(f"    - {feat} < {sl_m:.4f} (SL avg)")

print(f"\n{'='*65}")
print("  END OF ALPHA ANATOMY")
print("=" * 65)
