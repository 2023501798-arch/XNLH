"""
Lunar Declination Validation
==============================
Out-of-sample and cross-asset validation.
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime
import math
from scipy import stats


def load_asset(symbol, start='2020-01-01'):
    """Load asset data."""
    db = sqlite3.connect('D:/XNLH/data/clean_data.db')
    df = pd.read_sql(f'''
        SELECT ts, open, high, low, close, volume FROM ohlc_1h
        WHERE symbol="{symbol}" AND ts>="{start}" ORDER BY ts
    ''', db)
    db.close()
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    return df


def get_lunar_declination(dt):
    """Calculate lunar declination."""
    TROPICAL_MONTH =27.321661
    REF = datetime(2000,1,1,0,0)
    delta = dt - REF
    days = delta.total_seconds() /86400
    declination =28.5 * math.sin(2 * math.pi * days / TROPICAL_MONTH)
    return declination


def run_backtest(df, sl_pct=0.08, tp_pct=0.15):
    """Run backtest with SL/TP."""
    df = df.copy()
    df['lunar_decl'] = df.index.map(get_lunar_declination)

    trades = []
    pos = None
    fee = 0.0007

    for i in range(1, len(df)):
        price = df['close'].iloc[i]
        high = df['high'].iloc[i]
        low = df['low'].iloc[i]
        ts = df.index[i]
        decl = df['lunar_decl'].iloc[i]

        signal = 1 if decl > 0 else -1

        if pos is not None:
            side = pos['side']
            entry = pos['entry']
            exit_reason = None
            exit_price = None

            if sl_pct:
                if side == 'long' and low <= entry * (1 - sl_pct):
                    exit_reason = 'stop_loss'
                    exit_price = entry * (1 - sl_pct)
                elif side == 'short' and high >= entry * (1 + sl_pct):
                    exit_reason = 'stop_loss'
                    exit_price = entry * (1 + sl_pct)

            if tp_pct and not exit_reason:
                if side == 'long' and high >= entry * (1 + tp_pct):
                    exit_reason = 'take_profit'
                    exit_price = entry * (1 + tp_pct)
                elif side == 'short' and low <= entry * (1 - tp_pct):
                    exit_reason = 'take_profit'
                    exit_price = entry * (1 - tp_pct)

            if not exit_reason:
                if (side == 'long' and signal != 1) or \
                   (side == 'short' and signal != -1):
                    exit_reason = 'signal_change'
                    exit_price = price

            if exit_reason:
                if exit_price is None:
                    exit_price = price
                pnl = exit_price / entry - 1 if side == 'long' else 1 - exit_price / entry
                pnl -= fee * 2
                trades.append({
                    'entry_time': pos['entry_time'],
                    'exit_time': ts,
                    'side': side,
                    'entry': entry,
                    'exit': exit_price,
                    'pnl': pnl,
                    'hold_hours': (ts - pos['entry_time']).total_seconds() / 3600,
                    'exit_reason': exit_reason,
                })
                pos = None

        if pos is None:
            side = 'long' if signal == 1 else 'short'
            pos = {'side': side, 'entry': price, 'entry_time': ts}

    if pos is not None:
        price = df['close'].iloc[-1]
        ts = df.index[-1]
        side = pos['side']
        pnl = price / pos['entry'] - 1 if side == 'long' else 1 - price / pos['entry']
        pnl -= fee * 2
        trades.append({
            'entry_time': pos['entry_time'],
            'exit_time': ts,
            'side': side,
            'entry': pos['entry'],
            'exit': price,
            'pnl': pnl,
            'hold_hours': (ts - pos['entry_time']).total_seconds() / 3600,
            'exit_reason': 'end_of_data',
        })

    return pd.DataFrame(trades)


def analyze(trades, label=''):
    """Analyze results."""
    if len(trades) == 0:
        print(f'{label}: No trades')
        return None

    ret = trades['pnl']
    total_ret = (1 + ret).prod() - 1
    wr = (ret > 0).mean()
    sharpe = ret.mean() / ret.std() * np.sqrt(len(ret) / ((trades['exit_time'].max() - trades['exit_time'].min()).days / 365)) if ret.std() > 0 else 0
    mdd = ((1 + ret).cumprod() / (1 + ret).cumprod().cummax() - 1).min()

    print(f'  {label}: {len(trades)} trades, WR={wr*100:.1f}%, Ret={total_ret*100:+.1f}%, Sharpe={sharpe:.2f}, MDD={mdd*100:.1f}%')
    return trades


def test_time_periods(df, asset='BTC'):
    """Test on different time periods."""
    print(f'\n{"="*60}')
    print(f'  TIME PERIOD VALIDATION: {asset}')
    print(f'{"="*60}')

    periods = [
        ('2020-01-01', '2021-12-31', '2020-2021'),
        ('2022-01-01', '2023-12-31', '2022-2023'),
        ('2024-01-01', '2026-07-16', '2024-2026'),
        ('2020-01-01', '2022-12-31', '2020-2022 (IS)'),
        ('2023-01-01', '2026-07-16', '2023-2026 (OOS)'),
    ]

    for start, end, label in periods:
        subset = df[(df.index >= start) & (df.index <= end)]
        if len(subset) < 100:
            print(f'  {label}: Insufficient data')
            continue
        trades = run_backtest(subset)
        analyze(trades, label)


def test_cross_assets():
    """Test on different assets."""
    print(f'\n{"="*60}')
    print(f'  CROSS-ASSET VALIDATION')
    print(f'{"="*60}')

    assets = {
        'BTC-BINANCE': 'BTC',
        'ETH-USDT-SWAP': 'ETH',
        'HYPE-BINANCE': 'HYPE',
        'ZEC-BINANCE': 'ZEC',
        'XAU-USDT-SWAP': 'Gold',
        'SPY-USDT-SWAP': 'SPY',
        'QQQ-USDT-SWAP': 'QQQ',
    }

    results = []
    for symbol, name in assets.items():
        try:
            df = load_asset(symbol, '2022-01-01')
            if len(df) < 100:
                print(f'  {name}: Insufficient data')
                continue
            trades = run_backtest(df)
            ret = (1 + trades['pnl']).prod() - 1
            wr = (trades['pnl'] > 0).mean()
            sharpe = trades['pnl'].mean() / trades['pnl'].std() * np.sqrt(len(trades) / ((trades['exit_time'].max() - trades['exit_time'].min()).days / 365)) if trades['pnl'].std() > 0 else 0
            results.append({'asset': name, 'trades': len(trades), 'wr': wr, 'ret': ret, 'sharpe': sharpe})
            analyze(trades, name)
        except Exception as e:
            print(f'  {name}: Error - {e}')

    return results


def test_statistical_significance(df, asset='BTC'):
    """Test statistical significance of lunar declination effect."""
    print(f'\n{"="*60}')
    print(f'  STATISTICAL SIGNIFICANCE: {asset}')
    print(f'{"="*60}')

    df = df.copy()
    df['lunar_decl'] = df.index.map(get_lunar_declination)
    df['ret_24h'] = df['close'].pct_change(24)

    north = df[df['lunar_decl'] > 10]['ret_24h'].dropna()
    south = df[df['lunar_decl'] < -10]['ret_24h'].dropna()
    neutral = df[(df['lunar_decl'] >= -10) & (df['lunar_decl'] <= 10)]['ret_24h'].dropna()

    print(f'\nReturns by Declination:')
    print(f'  North (>10°): {north.mean()*100:+.4f}% (n={len(north)})')
    print(f'  Neutral: {neutral.mean()*100:+.4f}% (n={len(neutral)})')
    print(f'  South (<-10°): {south.mean()*100:+.4f}% (n={len(south)})')

    # t-test
    t_stat, p_val = stats.ttest_ind(north, south)
    print(f'\nt-test (North vs South):')
    print(f'  t-statistic: {t_stat:.3f}')
    print(f'  p-value: {p_val:.6f}')
    print(f'  Significant at5%: {"YES" if p_val < 0.05 else "NO"}')
    print(f'  Significant at1%: {"YES" if p_val < 0.01 else "NO"}')

    # Effect size (Cohen's d)
    pooled_std = np.sqrt((north.std()**2 + south.std()**2) / 2)
    cohens_d = (north.mean() - south.mean()) / pooled_std
    print(f'\nEffect Size:')
    print(f'  Cohen\'s d: {cohens_d:.3f}')
    print(f'  Interpretation: {"Large" if abs(cohens_d) > 0.8 else "Medium" if abs(cohens_d) > 0.5 else "Small"}')


def test_rolling_performance(df):
    """Test rolling performance stability."""
    print(f'\n{"="*60}')
    print(f'  ROLLING PERFORMANCE STABILITY')
    print(f'{"="*60}')

    # Split into yearly chunks
    years = df.index.year.unique()
    print(f'\nYearly Performance:')
    for year in sorted(years):
        subset = df[df.index.year == year]
        if len(subset) < 100:
            continue
        trades = run_backtest(subset)
        if len(trades) > 0:
            ret = (1 + trades['pnl']).prod() - 1
            wr = (trades['pnl'] > 0).mean()
            print(f'  {year}: {len(trades)} trades, WR={wr*100:.1f}%, Ret={ret*100:+.1f}%')


if __name__ == '__main__':
    print('Loading BTC data...')
    df = load_asset('BTC-BINANCE', '2020-01-01')
    print(f'Data: {len(df)} rows, {df.index[0]} to {df.index[-1]}')

    # Test1: Time periods
    test_time_periods(df, 'BTC')

    # Test2: Cross assets
    test_cross_assets()

    # Test3: Statistical significance
    test_statistical_significance(df, 'BTC')

    # Test4: Rolling performance
    test_rolling_performance(df)
