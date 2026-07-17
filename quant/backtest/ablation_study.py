"""
Ablation Study: ask_pressure Alpha 的边际贡献分析
=================================================
四组对比:
1. 只有 ask_pressure
2. ask_pressure + Volatility 过滤
3. ask_pressure + Depth 过滤
4. ask_pressure + Volatility + Depth

比较 PF、WR、交易数、PnL、MDD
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
    # Depth
    df_sym['total_depth'] = df_sym['bid_wall_20'] + df_sym['ask_wall_20']
    # Signal
    short_fn = factory.get('ask_pressure')
    df_sym['sig'] = short_fn(df_sym, threshold=0.3).values
    return df_sym

feature_coins = {sym: compute_features(df_sym) for sym, df_sym in coins.items()}
all_rows = list(feature_coins.values())
merged = pd.concat(all_rows).sort_values('timestamp').reset_index(drop=True)


def run_backtest(data, filters=None, label=''):
    """Run backtest with optional filters.
    filters: dict of {column: condition_fn}
    """
    tp = 0.005; sl = 0.01; max_hold = 4.0; slip = 2.0 / 10000
    positions = {}; trades = []

    for _, row in data.iterrows():
        sym = row['symbol']; price = row['last_price']; t = row['timestamp']

        # Exit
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
                trades.append({'pnl_pct': actual_ret * 100, 'reason': exit_reason, 'hours': hours})
                del positions[sym]

        # Entry
        if sym not in positions and row['sig'] == 1:
            hour = t.hour + t.minute / 60.0
            if not (hour >= 22.0 or hour < 4.0): continue

            # Apply filters
            skip = False
            if filters:
                for col, cond in filters.items():
                    if not cond(row[col]):
                        skip = True
                        break
            if skip: continue

            entry_price = price * (1 - slip)
            positions[sym] = {'entry_price': entry_price, 'entry_time': t}

    # Close remaining
    for sym in list(positions.keys()):
        pos = positions[sym]
        last_price = data[data['symbol'] == sym].iloc[-1]['last_price']
        exit_price = last_price * (1 + slip)
        actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
        trades.append({'pnl_pct': actual_ret * 100, 'reason': 'end_of_data', 'hours': 0})

    return trades


def analyze(trades, label):
    if not trades:
        return {'label': label, 'trades': 0, 'wr': 0, 'pf': 0, 'pnl': 0, 'mdd': 0}
    tdf = pd.DataFrame(trades)
    w = tdf[tdf['pnl_pct'] > 0]
    l = tdf[tdf['pnl_pct'] <= 0]
    wr = len(w) / len(tdf) * 100
    pf = abs(w['pnl_pct'].sum()) / abs(l['pnl_pct'].sum()) if len(l) > 0 and l['pnl_pct'].sum() != 0 else 999
    pnl = tdf['pnl_pct'].sum()
    # MDD
    cumulative = tdf['pnl_pct'].cumsum()
    peak = cumulative.cummax()
    dd = (cumulative - peak)
    mdd = dd.min()
    return {'label': label, 'trades': len(tdf), 'wr': round(wr, 1),
            'pf': round(pf, 2), 'pnl': round(pnl, 2), 'mdd': round(mdd, 2)}


# Define ablation groups
# Depth threshold: median of total_depth across all signals
depth_median = merged[merged['sig'] == 1]['total_depth'].median()

groups = [
    ("① ask_pressure only", None),
    ("② + Vol filter", {'vol_regime': lambda v: v == 'normal'}),
    ("③ + Depth filter", {'total_depth': lambda d: d > depth_median}),
    ("④ + Vol + Depth", {
        'vol_regime': lambda v: v == 'normal',
        'total_depth': lambda d: d > depth_median,
    }),
]

print("=" * 70)
print("  Ablation Study: ask_pressure<-0.3 Alpha 分解")
print("=" * 70)
print(f"\n  Depth median (at signal): {depth_median:.0f}")

results = []
for label, filters in groups:
    trades = run_backtest(merged, filters=filters, label=label)
    r = analyze(trades, label)
    results.append(r)

print(f"\n  {'Group':28s} {'Trades':>6s} {'WR%':>6s} {'PF':>6s} {'PnL%':>8s} {'MDD%':>8s}")
print(f"  {'-'*65}")
for r in results:
    print(f"  {r['label']:28s} {r['trades']:>6d} {r['wr']:>5.1f}% {r['pf']:>5.2f} {r['pnl']:>+7.2f}% {r['mdd']:>+7.2f}%")

# Marginal contribution
print(f"\n  --- 边际贡献 ---")
base = results[0]
for r in results[1:]:
    pf_lift = r['pf'] - base['pf']
    pnl_lift = r['pnl'] - base['pnl']
    trade_reduction = base['trades'] - r['trades']
    print(f"  {r['label']:28s}: PF {pf_lift:+.2f}, PnL {pnl_lift:+.2f}%, -{trade_reduction} trades")

# Per-regime breakdown for each group
print(f"\n  --- 各组按 Regime ---")
for label, filters in groups:
    trades = run_backtest(merged, filters=filters, label=label)
    if not trades:
        continue

    # Build trade df with regime info
    # Need to re-simulate with regime tracking
    tp = 0.005; sl = 0.01; max_hold = 4.0; slip = 2.0 / 10000
    positions = {}; regime_trades = []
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
                regime_trades.append({
                    'pnl_pct': actual_ret * 100,
                    'vol': pos['vol'], 'depth_regime': pos['depth_r'],
                })
                del positions[sym]
        if sym not in positions and row['sig'] == 1:
            hour = t.hour + t.minute / 60.0
            if not (hour >= 22.0 or hour < 4.0): continue
            skip = False
            if filters:
                for col, cond in filters.items():
                    if not cond(row[col]):
                        skip = True; break
            if skip: continue
            depth_r = 'deep' if row['total_depth'] > depth_median else 'shallow'
            entry_price = price * (1 - slip)
            positions[sym] = {'entry_price': entry_price, 'entry_time': t,
                              'vol': row['vol_regime'], 'depth_r': depth_r}
    for sym in list(positions.keys()):
        pos = positions[sym]
        last_price = merged[merged['symbol'] == sym].iloc[-1]['last_price']
        exit_price = last_price * (1 + slip)
        actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
        regime_trades.append({
            'pnl_pct': actual_ret * 100, 'vol': pos['vol'], 'depth_regime': pos['depth_r'],
        })

    rdf = pd.DataFrame(regime_trades)
    if len(rdf) == 0:
        continue

    short_label = label.split(' ', 1)[1] if ' ' in label else label
    print(f"\n  {label}:")
    print(f"    {'':14s} {'Normal':>14s} {'High Vol':>14s}")
    print(f"    {'-'*44}")
    for depth_r in ['shallow', 'deep']:
        row_str = f"    {depth_r:12s}"
        for vol in ['normal', 'high_vol']:
            sub = rdf[(rdf['depth_regime'] == depth_r) & (rdf['vol'] == vol)]
            if len(sub) < 3:
                row_str += f" {'  -':>14s}"
                continue
            w = sub[sub['pnl_pct'] > 0]
            l = sub[sub['pnl_pct'] <= 0]
            wr = len(w) / len(sub) * 100
            pf = abs(w['pnl_pct'].sum()) / abs(l['pnl_pct'].sum()) if len(l) > 0 and l['pnl_pct'].sum() != 0 else 999
            cell = f"{len(sub):3d} PF{pf:.1f}"
            row_str += f" {cell:>14s}"
        print(row_str)
