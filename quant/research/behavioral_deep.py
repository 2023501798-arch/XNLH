"""
Behavioral Pattern Deep Research
=================================
Deeper analysis of market microstructure patterns.
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3
import pandas as pd
import numpy as np
from scipy import stats


def load_multi_coin(start='2024-01-01'):
    """Load multiple coins for cross-asset analysis."""
    db = sqlite3.connect('D:/XNLH/data/clean_data.db')
    coins = {
        'BTC': 'BTC-BINANCE',
        'ETH': 'ETH-USDT-SWAP',
        'HYPE': 'HYPE-BINANCE',
        'ZEC': 'ZEC-BINANCE',
    }
    data = {}
    for name, symbol in coins.items():
        df = pd.read_sql(f'''
            SELECT ts, open, high, low, close, volume
            FROM ohlc_1h
            WHERE symbol="{symbol}" AND ts>="{start}"
            ORDER BY ts
        ''', db)
        df['ts'] = pd.to_datetime(df['ts'])
        df = df.set_index('ts')
        data[name] = df
    db.close()
    return data


def analyze_momentum_reversal(df, label='BTC'):
    """Analyze momentum vs mean reversion at different timeframes."""
    df = df.copy()
    print('='*60)
    print(f'  Momentum vs Reversal: {label}')
    print('='*60)

    for lookback in [1, 4, 12, 24, 48, 168]:
        df[f'ret_{lookback}h'] = df['close'].pct_change(lookback)

        # Split into quintiles
        df[f'quintile_{lookback}h'] = pd.qcut(df[f'ret_{lookback}h'], 5, labels=False, duplicates='drop')

        print(f'\n{lookback}h lookback:')
        print(f'  {"Quintile":>10} {"Avg Ret":>10} {"Fwd 1h":>10} {"Fwd 4h":>10} {"Fwd 24h":>10}')
        print('  ' + '-'*55)

        for q in range(5):
            subset = df[df[f'quintile_{lookback}h'] == q]
            if len(subset) < 100:
                continue
            avg_ret = subset[f'ret_{lookback}h'].mean()
            fwd_1h = subset['close'].pct_change(1).shift(-1).mean()
            fwd_4h = subset['close'].pct_change(4).shift(-4).mean()
            fwd_24h = subset['close'].pct_change(24).shift(-24).mean()
            print(f'  {q:>10} {avg_ret*100:>9.3f}% {fwd_1h*100:>9.3f}% {fwd_4h*100:>9.3f}% {fwd_24h*100:>9.3f}%')

        # Is there momentum or reversal?
        low_q = df[df[f'quintile_{lookback}h'] == 0]
        high_q = df[df[f'quintile_{lookback}h'] == 4]
        if len(low_q) > 100 and len(high_q) > 100:
            low_fwd = low_q['close'].pct_change(24).shift(-24).mean()
            high_fwd = high_q['close'].pct_change(24).shift(-24).mean()
            if high_fwd > low_fwd:
                print(f'  -> MOMENTUM (high quintile continues)')
            else:
                print(f'  -> REVERSAL (low quintile recovers)')


def analyze_volatility_clustering(df, label='BTC'):
    """Analyze if high volatility periods cluster together."""
    df = df.copy()
    df['ret_1h'] = df['close'].pct_change(1)
    df['vol_24h'] = df['ret_1h'].rolling(24).std()
    df['vol_percentile'] = df['vol_24h'].rolling(168).rank(pct=True)

    print('\n' + '='*60)
    print(f'  Volatility Clustering: {label}')
    print('='*60)

    # After high volatility, what happens?
    high_vol = df[df['vol_percentile'] > 0.8]
    low_vol = df[df['vol_percentile'] < 0.2]

    print(f'\nAfter HIGH volatility (>80th percentile):')
    for fwd in [1, 4, 12, 24]:
        fwd_ret = high_vol['close'].pct_change(fwd).shift(-fwd).dropna()
        fwd_vol = high_vol['vol_24h'].shift(-fwd).dropna()
        print(f'  {fwd}h later: ret={fwd_ret.mean()*100:+.4f}%, vol={fwd_vol.mean()*100:.4f}%')

    print(f'\nAfter LOW volatility (<20th percentile):')
    for fwd in [1, 4, 12, 24]:
        fwd_ret = low_vol['close'].pct_change(fwd).shift(-fwd).dropna()
        fwd_vol = low_vol['vol_24h'].shift(-fwd).dropna()
        print(f'  {fwd}h later: ret={fwd_ret.mean()*100:+.4f}%, vol={fwd_vol.mean()*100:.4f}%')

    # Does volatility predict volatility?
    print(f'\nVolatility autocorrelation:')
    for lag in [1, 4, 12, 24]:
        corr = df['vol_24h'].corr(df['vol_24h'].shift(lag))
        print(f'  Lag {lag}h: {corr:.3f}')


def analyze_intraday_patterns(df, label='BTC'):
    """Analyze intraday patterns by hour."""
    df = df.copy()
    df['ret_1h'] = df['close'].pct_change(1)
    df['hour'] = df.index.hour
    df['abs_ret'] = df['ret_1h'].abs()

    print('\n' + '='*60)
    print(f'  Intraday Patterns: {label}')
    print('='*60)

    # Average absolute return by hour (volatility proxy)
    hourly_vol = df.groupby('hour')['abs_ret'].mean()
    print(f'\nAverage absolute return by hour (volatility proxy):')
    print(f'  {"Hour":>6} {"Volatility":>12} {"Relative":>10}')
    print('  ' + '-'*30)
    avg_vol = hourly_vol.mean()
    for h in range(24):
        rel = hourly_vol.loc[h] / avg_vol
        bar = '#' * int(rel * 20)
        print(f'  {h:>6} {hourly_vol.loc[h]*100:>11.4f}% {rel:>9.2f}x {bar}')

    # Most volatile hours
    best_vol_hours = hourly_vol.nlargest(3)
    worst_vol_hours = hourly_vol.nsmallest(3)
    print(f'\nMost volatile hours: {list(best_vol_hours.index)} UTC')
    print(f'Least volatile hours: {list(worst_vol_hours.index)} UTC')


def analyze_lead_lag(data):
    """Analyze lead-lag relationships between coins."""
    print('\n' + '='*60)
    print('  Lead-Lag Analysis')
    print('='*60)

    # Calculate returns
    returns = {}
    for name, df in data.items():
        returns[name] = df['close'].pct_change(1)

    ret_df = pd.DataFrame(returns)

    # Cross-correlation at different lags
    print(f'\nCross-correlation (BTC leads):')
    print(f'  {"Lag":>6} {"BTC-ETH":>10} {"BTC-HYPE":>10} {"BTC-ZEC":>10}')
    print('  ' + '-'*40)

    for lag in [0, 1, 2, 4, 8, 12, 24]:
        corr_eth = ret_df['BTC'].corr(ret_df['ETH'].shift(lag))
        corr_hype = ret_df['BTC'].corr(ret_df['HYPE'].shift(lag))
        corr_zec = ret_df['BTC'].corr(ret_df['ZEC'].shift(lag))
        print(f'  {lag:>6} {corr_eth:>9.3f} {corr_hype:>9.3f} {corr_zec:>9.3f}')

    # Does BTC predict altcoins?
    print(f'\nPredictive power (BTC return -> altcoin future return):')
    for coin in ['ETH', 'HYPE', 'ZEC']:
        for lag in [1, 4, 12, 24]:
            corr = ret_df[coin].shift(-lag).corr(ret_df['BTC'])
            if abs(corr) > 0.1:
                print(f'  BTC -> {coin} (+{lag}h): {corr:.3f}')


def analyze_regime_transitions(df, label='BTC'):
    """Analyze transitions between market regimes."""
    df = df.copy()
    df['ret_24h'] = df['close'].pct_change(24)
    df['vol_24h'] = df['ret_24h'].rolling(24).std()

    # Define regimes
    df['regime'] = 'neutral'
    df.loc[df['ret_24h'] > 0.03, 'regime'] = 'bull'
    df.loc[df['ret_24h'] < -0.03, 'regime'] = 'bear'
    df.loc[df['vol_24h'] > df['vol_24h'].quantile(0.8), 'regime'] = 'volatile'

    print('\n' + '='*60)
    print(f'  Regime Transitions: {label}')
    print('='*60)

    # Transition probabilities
    df['next_regime'] = df['regime'].shift(-24)
    transitions = pd.crosstab(df['regime'], df['next_regime'], normalize='index')

    print(f'\nTransition probabilities (current -> 24h later):')
    print(transitions.round(3))

    # Expected return by regime
    print(f'\nExpected 24h return by current regime:')
    for regime in ['bull', 'bear', 'neutral', 'volatile']:
        subset = df[df['regime'] == regime]
        if len(subset) > 100:
            fwd = subset['close'].pct_change(24).shift(-24).mean()
            print(f'  {regime:>10}: {fwd*100:+.4f}%')


def analyze_funding_rate_behavior():
    """Analyze funding rate patterns."""
    print('\n' + '='*60)
    print('  Funding Rate Behavior')
    print('='*60)

    db = sqlite3.connect('D:/XNLH/data/funding_binance.db')
    fr = pd.read_sql('''
        SELECT ts, rate FROM funding_rate
        WHERE inst_id="BTC-USDT-SWAP" AND ts>="2024-01-01"
        ORDER BY ts
    ''', db)
    db.close()

    fr['ts'] = pd.to_datetime(fr['ts'])
    fr = fr.set_index('ts')

    # Load price
    db = sqlite3.connect('D:/XNLH/data/clean_data.db')
    price = pd.read_sql('''
        SELECT ts, close FROM ohlc_1h
        WHERE symbol="BTC-BINANCE" AND ts>="2024-01-01"
        ORDER BY ts
    ''', db)
    db.close()
    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts')

    # Merge
    merged = fr.join(price, how='inner').dropna()
    merged['fwd_24h'] = merged['close'].pct_change(24).shift(-24)

    print(f'\nFunding rate stats:')
    print(f'  Mean: {merged["rate"].mean()*100:.4f}%')
    print(f'  Std: {merged["rate"].std()*100:.4f}%')
    print(f'  Min: {merged["rate"].min()*100:.4f}%')
    print(f'  Max: {merged["rate"].max()*100:.4f}%')

    # Extreme funding rates
    print(f'\nAfter extreme funding rates:')
    high_fr = merged[merged['rate'] > merged['rate'].quantile(0.9)]
    low_fr = merged[merged['rate'] < merged['rate'].quantile(0.1)]

    if len(high_fr) > 50:
        print(f'  High funding (>90th): fwd_24h={high_fr["fwd_24h"].mean()*100:+.4f}% (n={len(high_fr)})')
    if len(low_fr) > 50:
        print(f'  Low funding (<10th): fwd_24h={low_fr["fwd_24h"].mean()*100:+.4f}% (n={len(low_fr)})')


if __name__ == '__main__':
    print('Loading data...')
    data = load_multi_coin('2024-01-01')
    print(f'Loaded {len(data)} coins')

    # Run analyses
    analyze_momentum_reversal(data['BTC'], 'BTC')
    analyze_volatility_clustering(data['BTC'], 'BTC')
    analyze_intraday_patterns(data['BTC'], 'BTC')
    analyze_lead_lag(data)
    analyze_regime_transitions(data['BTC'], 'BTC')
    analyze_funding_rate_behavior()
