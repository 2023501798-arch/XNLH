"""
Protocol v1.1 — Orderbook Feature Validation
==============================================
Test orderbook imbalance + spread as trading signals.

Signals:
  OB1: imbalance > 0.3 (buy pressure) → LONG BTC
  OB2: spread_bps > median (wide spread) → LONG BTC
  OB3: imbalance > 0.3 AND spread wide → LONG BTC (combined)

Protocol layers:
  1. Predictive — IC test
  2. Statistical — bootstrap
  3. Probabilistic — win rate confidence
  4. Economic — backtest with P&L
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np
from scipy import stats
from datetime import datetime

OB_DB = '/opt/xnlh/data/orderbook.db'
KLINES_DB = '/opt/xnlh/data/full_market.db'


def load_orderbook():
    conn = sqlite3.connect(OB_DB)
    df = pd.read_sql("SELECT timestamp, symbol, last_price, imbalance, spread, bid_wall_20, ask_wall_20, buy_ratio FROM snapshots WHERE symbol='BTC/USDT:USDT' ORDER BY timestamp", conn)
    conn.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'], format='ISO8601')
    return df


def load_klines_1h():
    conn = sqlite3.connect(KLINES_DB)
    df = pd.read_sql("SELECT ts, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-USDT' AND bar='1H' ORDER BY ts", conn)
    conn.close()
    df['ts'] = pd.to_datetime(df['ts'], format='ISO8601')
    return df


def align_signals(ob_df, kl_df, forward_hours=1):
    """Align orderbook signals with kline forward returns."""
    # Compute orderbook features
    ob_df['spread_bps'] = ob_df['spread'] / (ob_df['last_price'] + 1e-10) * 10000
    ob_df['depth_ratio'] = ob_df['bid_wall_20'] / (ob_df['ask_wall_20'] + 1e-10)
    ob_df['imb_ema3'] = ob_df['imbalance'].ewm(span=3).mean()

    # Aggregate orderbook to hourly (take last value per hour)
    ob_df['hour'] = ob_df['timestamp'].dt.floor('h')
    ob_hourly = ob_df.groupby('hour').agg({
        'imbalance': 'last',
        'spread_bps': 'last',
        'depth_ratio': 'last',
        'buy_ratio': 'last',
        'bid_wall_20': 'last',
        'ask_wall_20': 'last',
        'last_price': 'last',
    }).reset_index()
    ob_hourly = ob_hourly.rename(columns={'hour': 'ts'})

    # Merge with klines
    kl_df = kl_df.merge(ob_hourly, on='ts', how='left', suffixes=('', '_ob'))

    # Forward return
    kl_df['fwd_ret'] = kl_df['close'].pct_change(forward_hours).shift(-forward_hours)

    return kl_df


def layer1_predictive(df, feature_col, threshold, direction='above'):
    """Layer 1: IC test."""
    if direction == 'above':
        mask = df[feature_col] > threshold
    else:
        mask = df[feature_col] < threshold

    valid = df[[feature_col, 'fwd_ret']].dropna()
    if len(valid) < 20:
        return None

    ic, pval = stats.spearmanr(valid[feature_col], valid['fwd_ret'])
    if np.isnan(ic):
        return None

    # Directional
    if mask.sum() < 5:
        return None
    sig_ret = df.loc[mask, 'fwd_ret'].dropna()
    nonsig_ret = df.loc[~mask, 'fwd_ret'].dropna()

    return {
        'ic': round(ic, 4),
        'pval': round(pval, 4),
        'n_signal': int(mask.sum()),
        'avg_ret_signal': round(sig_ret.mean() * 100, 4),
        'avg_ret_nonsignal': round(nonsig_ret.mean() * 100, 4),
        'spread': round((sig_ret.mean() - nonsig_ret.mean()) * 100, 4),
        'wr_signal': round((sig_ret > 0).mean() * 100, 1),
    }


def layer2_bootstrap(df, feature_col, threshold, direction='above', n_boot=1000):
    """Layer 2: Bootstrap significance."""
    if direction == 'above':
        mask = df[feature_col] > threshold
    else:
        mask = df[feature_col] < threshold

    sig_ret = df.loc[mask, 'fwd_ret'].dropna().values
    nonsig_ret = df.loc[~mask, 'fwd_ret'].dropna().values

    if len(sig_ret) < 5 or len(nonsig_ret) < 10:
        return None

    rng = np.random.default_rng(42)
    boot_spreads = []
    for _ in range(n_boot):
        s1 = rng.choice(sig_ret, size=len(sig_ret), replace=True)
        s2 = rng.choice(nonsig_ret, size=len(nonsig_ret), replace=True)
        boot_spreads.append(s1.mean() - s2.mean())

    boot_spreads = np.array(boot_spreads)
    p_val = (boot_spreads < 0).mean() if boot_spreads.mean() > 0 else (boot_spreads > 0).mean()

    return {
        'boot_mean': round(boot_spreads.mean() * 100, 4),
        'boot_std': round(boot_spreads.std() * 100, 4),
        'p_val': round(p_val, 4),
        'ci_low': round(np.percentile(boot_spreads, 2.5) * 100, 4),
        'ci_high': round(np.percentile(boot_spreads, 97.5) * 100, 4),
    }


def layer4_backtest(ob_df, signal_func, hold_hours=4, stop_loss=0.05):
    """Layer 4: Simple backtest on orderbook data."""
    cap = 1.0
    trades = []
    fee = 0.001
    position = None

    for i in range(len(ob_df)):
        row = ob_df.iloc[i]
        t = row['timestamp']
        price = row['last_price']

        if position:
            ret = price / position['entry'] - 1
            hrs = (t - position['time']).total_seconds() / 3600
            ex = None
            if ret <= -stop_loss:
                ex = 'stop_loss'
            elif hrs >= hold_hours:
                ex = 'time_exit'
            if ex:
                pnl = ret - fee
                cap *= (1 + pnl)
                trades.append({'ret': ret, 'reason': ex, 'hrs': hrs})
                position = None

        if not position and signal_func(row):
            position = {'entry': price, 'time': t}

    # Close remaining
    if position:
        price = ob_df.iloc[-1]['last_price']
        ret = price / position['entry'] - 1
        cap *= (1 + ret - fee)
        trades.append({'ret': ret, 'reason': 'end', 'hrs': 0})

    return trades, cap


def run_protocol():
    print('=' * 70)
    print('  Protocol v1.1 — Orderbook Feature Validation')
    print('=' * 70)

    ob_df = load_orderbook()
    kl_df = load_klines_1h()
    df = align_signals(ob_df, kl_df, forward_hours=1)

    print(f'\n  Orderbook rows: {len(ob_df)}')
    print(f'  Kline rows: {len(kl_df)}')
    print(f'  Merged rows: {len(df.dropna(subset=["fwd_ret"]))}')

    # Define signals
    signals = {
        'OB1_imbalance': {
            'feature': 'imbalance', 'threshold': 0.3, 'direction': 'above',
            'desc': 'Buy pressure (imbalance > 0.3)',
        },
        'OB2_spread': {
            'feature': 'spread_bps', 'threshold': None, 'direction': 'above',
            'desc': 'Wide spread (above median)',
        },
        'OB3_combined': {
            'feature': 'imbalance', 'threshold': 0.3, 'direction': 'above',
            'desc': 'Imbalance + spread combined',
        },
    }

    # For OB2, use median as threshold
    valid_spread = df['spread_bps'].dropna()
    if len(valid_spread) > 0:
        signals['OB2_spread']['threshold'] = valid_spread.median()

    results = []
    for sig_name, sig_def in signals.items():
        print(f'\n  {"="*50}')
        print(f'  {sig_name}: {sig_def["desc"]}')
        print(f'  {"="*50}')

        # Layer 1: Predictive
        l1 = layer1_predictive(df, sig_def['feature'], sig_def['threshold'], sig_def['direction'])
        if l1:
            print(f'  Layer 1 (Predictive):')
            print(f'    IC: {l1["ic"]:+.4f} (p={l1["pval"]:.4f})')
            print(f'    Signal avg ret: {l1["avg_ret_signal"]:+.4f}%')
            print(f'    Non-signal avg ret: {l1["avg_ret_nonsignal"]:+.4f}%')
            print(f'    Spread: {l1["spread"]:+.4f}%')
            print(f'    WR (signal): {l1["wr_signal"]:.1f}%')
            print(f'    N signal: {l1["n_signal"]}')

        # Layer 2: Bootstrap
        l2 = layer2_bootstrap(df, sig_def['feature'], sig_def['threshold'], sig_def['direction'])
        if l2:
            print(f'  Layer 2 (Bootstrap):')
            print(f'    Mean spread: {l2["boot_mean"]:+.4f}%')
            print(f'    95% CI: [{l2["ci_low"]:+.4f}%, {l2["ci_high"]:+.4f}%]')
            print(f'    p-value: {l2["p_val"]:.4f}')

        # Layer 4: Backtest
        if sig_name == 'OB3_combined':
            sig_func = lambda r: r.get('imbalance', 0) > 0.3 and r.get('spread_bps', 0) > valid_spread.median()
        elif sig_name == 'OB2_spread':
            sig_func = lambda r: r.get('spread_bps', 0) > signals['OB2_spread']['threshold']
        else:
            sig_func = lambda r: r.get('imbalance', 0) > 0.3

        trades, final_cap = layer4_backtest(ob_df, sig_func, hold_hours=4, stop_loss=0.05)
        if trades:
            wins = sum(1 for t in trades if t['ret'] > 0)
            wr = wins / len(trades) * 100
            avg = np.mean([t['ret'] for t in trades]) * 100
            pf_num = sum(t['ret'] for t in trades if t['ret'] > 0)
            pf_den = abs(sum(t['ret'] for t in trades if t['ret'] < 0))
            pf = pf_num / pf_den if pf_den > 0 else float('inf')

            print(f'  Layer 4 (Backtest):')
            print(f'    Trades: {len(trades)}')
            print(f'    WR: {wr:.1f}%')
            print(f'    Avg ret: {avg:+.2f}%')
            print(f'    PF: {pf:.2f}')
            print(f'    Final: ${(final_cap * 470):.0f} (from $470)')
            print(f'    Return: {(final_cap - 1) * 100:+.1f}%')

            # Exit reasons
            reasons = {}
            for t in trades:
                r = t['reason']
                if r not in reasons:
                    reasons[r] = {'n': 0, 'ret': []}
                reasons[r]['n'] += 1
                reasons[r]['ret'].append(t['ret'])
            print(f'    Exits: ', end='')
            for r, s in reasons.items():
                print(f'{r}({s["n"]}, avg={np.mean(s["ret"])*100:+.1f}%) ', end='')
            print()

            results.append({
                'name': sig_name,
                'trades': len(trades),
                'wr': wr,
                'avg_ret': avg,
                'pf': pf,
                'final': final_cap,
                'return': (final_cap - 1) * 100,
            })

    # Summary
    print(f'\n  {"="*50}')
    print(f'  Protocol Summary')
    print(f'  {"="*50}')
    print(f'  {"Signal":<20} {"Trades":>7} {"WR%":>6} {"AvgRet":>8} {"PF":>6} {"Return":>8}')
    print(f'  {"-"*58}')
    for r in results:
        print(f'  {r["name"]:<20} {r["trades"]:>7} {r["wr"]:>5.1f}% {r["avg_ret"]:>+7.2f}% {r["pf"]:>5.2f} {r["return"]:>+7.1f}%')

    print('\n' + '=' * 70)


if __name__ == '__main__':
    run_protocol()
