"""
Celestial Factors Research
===========================
Research more celestial mechanics factors.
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


def load_btc(start='2022-01-01'):
    """Load BTC hourly data."""
    db = sqlite3.connect('D:/XNLH/data/clean_data.db')
    df = pd.read_sql(f'''
        SELECT ts, open, high, low, close, volume FROM ohlc_1h
        WHERE symbol="BTC-BINANCE" AND ts>="{start}" ORDER BY ts
    ''', db)
    db.close()
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    return df


def calculate_lunar_distance(dt):
    """
    Calculate lunar distance (perigee/apogee cycle).

    Perigee: Moon closest to Earth (stronger gravitational pull)
    Apogee: Moon farthest from Earth (weaker gravitational pull)
    """
    # Anomalistic month: time between successive perigees
    # Period: 27.554549 days
    ANOMALISTIC_MONTH = 27.554549
    REF = datetime(2000, 1, 10, 0, 0)  # Approximate perigee reference

    delta = dt - REF
    days = delta.total_seconds() / 86400
    # Phase: 0 = perigee, 0.5 = apogee
    phase = (days % ANOMALISTIC_MONTH) / ANOMALISTIC_MONTH
    # Distance variation: ~356,500 km (perigee) to ~406,700 km (apogee)
    # Normalized: 0 = closest, 1 = farthest
    distance = 0.5 + 0.5 * math.cos(2 * math.pi * phase)
    return distance, phase


def calculate_lunar_nodes(dt):
    """
    Calculate lunar nodes (where moon's orbit crosses ecliptic).

    North node: Moon crosses ecliptic going north
    South node: Moon crosses ecliptic going south

    Node cycle: 18.618 years (6798.4 days)
    """
    NODAL_CYCLE = 6798.4  # days
    REF = datetime(2000, 1, 10, 0, 0)  # Approximate north node reference

    delta = dt - REF
    days = delta.total_seconds() / 86400
    # Phase: 0 = north node, 0.5 = south node
    phase = (days % NODAL_CYCLE) / NODAL_CYCLE
    # Position: -1 to +1
    position = math.sin(2 * math.pi * phase)
    return position, phase


def calculate_eclipse_proximity(dt):
    """
    Calculate proximity to eclipse seasons.

    Eclipses occur when Sun is near lunar nodes (within ~18°)
    Eclipse seasons: ~34 days each, every ~173 days (half a year)
    """
    # Eclipse season cycle: ~173.3 days (half of eclipse year)
    ECLIPSE_SEASON = 173.3
    # Eclipse year: 346.6 days
    ECLIPSE_YEAR = 346.6

    REF = datetime(2000, 1, 1, 0, 0)  # Approximate reference

    delta = dt - REF
    days = delta.total_seconds() / 86400
    # Phase in eclipse year
    phase = (days % ECLIPSE_YEAR) / ECLIPSE_YEAR
    # Proximity to eclipse season (0 = far, 1 = near)
    # Eclipse seasons at phase 0 and 0.5
    proximity = max(0, math.cos(2 * math.pi * phase) - 0.5) * 2
    return proximity, phase


def test_lunar_distance(df):
    """Test lunar distance (perigee/apogee) effect."""
    print('=' * 60)
    print('  LUNAR DISTANCE (PERIGEE/APOGEE)')
    print('=' * 60)

    df = df.copy()
    df['lunar_dist'] = df.index.map(lambda x: calculate_lunar_distance(x)[0])
    df['ret_24h'] = df['close'].pct_change(24)

    # Split into close (perigee) and far (apogee)
    close = df[df['lunar_dist'] < 0.3]['ret_24h'].dropna()  # Near perigee
    far = df[df['lunar_dist'] > 0.7]['ret_24h'].dropna()    # Near apogee
    mid = df[(df['lunar_dist'] >= 0.3) & (df['lunar_dist'] <= 0.7)]['ret_24h'].dropna()

    print(f'\nReturns by Lunar Distance:')
    print(f'  Close (Perigee): {close.mean() * 100:+.4f}% (n={len(close)})')
    print(f'  Middle: {mid.mean() * 100:+.4f}% (n={len(mid)})')
    print(f'  Far (Apogee): {far.mean() * 100:+.4f}% (n={len(far)})')

    t_stat, p_val = stats.ttest_ind(close, far)
    print(f'\nt-test (Close vs Far):')
    print(f'  t-statistic: {t_stat:.3f}')
    print(f'  p-value: {p_val:.4f}')
    print(f'  Significant at 5%: {"YES" if p_val < 0.05 else "NO"}')


def test_lunar_nodes(df):
    """Test lunar node position effect."""
    print('\n' + '=' * 60)
    print('  LUNAR NODES')
    print('=' * 60)

    df = df.copy()
    df['node_pos'] = df.index.map(lambda x: calculate_lunar_nodes(x)[0])
    df['ret_24h'] = df['close'].pct_change(24)

    # Split into north node and south node
    north = df[df['node_pos'] > 0.3]['ret_24h'].dropna()
    south = df[df['node_pos'] < -0.3]['ret_24h'].dropna()

    print(f'\nReturns by Lunar Node Position:')
    print(f'  North Node: {north.mean() * 100:+.4f}% (n={len(north)})')
    print(f'  South Node: {south.mean() * 100:+.4f}% (n={len(south)})')

    t_stat, p_val = stats.ttest_ind(north, south)
    print(f'\nt-test (North vs South):')
    print(f'  t-statistic: {t_stat:.3f}')
    print(f'  p-value: {p_val:.4f}')
    print(f'  Significant at 5%: {"YES" if p_val < 0.05 else "NO"}')


def test_eclipse_proximity(df):
    """Test eclipse proximity effect."""
    print('\n' + '=' * 60)
    print('  ECLIPSE PROXIMITY')
    print('=' * 60)

    df = df.copy()
    df['eclipse_prox'] = df.index.map(lambda x: calculate_eclipse_proximity(x)[0])
    df['ret_24h'] = df['close'].pct_change(24)

    # Split into near eclipse and far from eclipse
    near = df[df['eclipse_prox'] > 0.5]['ret_24h'].dropna()
    far = df[df['eclipse_prox'] < 0.1]['ret_24h'].dropna()

    print(f'\nReturns by Eclipse Proximity:')
    print(f'  Near Eclipse: {near.mean() * 100:+.4f}% (n={len(near)})')
    print(f'  Far from Eclipse: {far.mean() * 100:+.4f}% (n={len(far)})')

    t_stat, p_val = stats.ttest_ind(near, far)
    print(f'\nt-test (Near vs Far):')
    print(f'  t-statistic: {t_stat:.3f}')
    print(f'  p-value: {p_val:.4f}')
    print(f'  Significant at 5%: {"YES" if p_val < 0.05 else "NO"}')


def test_combined_celestial(df):
    """Test combined celestial factors."""
    print('\n' + '=' * 60)
    print('  COMBINED CELESTIAL FACTORS')
    print('=' * 60)

    TROPICAL_MONTH = 27.321661
    REF_MOON = datetime(2000, 1, 6, 18, 14)

    def get_lunar_declination(dt):
        delta = dt - REF_MOON
        days = delta.total_seconds() / 86400
        return 28.5 * math.sin(2 * math.pi * days / TROPICAL_MONTH)

    df = df.copy()
    df['lunar_decl'] = df.index.map(get_lunar_declination)
    df['lunar_dist'] = df.index.map(lambda x: calculate_lunar_distance(x)[0])
    df['ret_24h'] = df['close'].pct_change(24)

    # Best conditions: Moon north + close to Earth
    best = df[(df['lunar_decl'] > 10) & (df['lunar_dist'] < 0.4)]['ret_24h'].dropna()
    worst = df[(df['lunar_decl'] < -10) & (df['lunar_dist'] < 0.4)]['ret_24h'].dropna()

    print(f'\nCombined Conditions:')
    print(f'  Moon North + Close (Perigee): {best.mean() * 100:+.4f}% (n={len(best)})')
    print(f'  Moon South + Close (Perigee): {worst.mean() * 100:+.4f}% (n={len(worst)})')

    if len(best) > 50 and len(worst) > 50:
        t_stat, p_val = stats.ttest_ind(best, worst)
        print(f'\nt-test:')
        print(f'  t-statistic: {t_stat:.3f}')
        print(f'  p-value: {p_val:.4f}')
        print(f'  Significant at 5%: {"YES" if p_val < 0.05 else "NO"}')


if __name__ == '__main__':
    print('Loading BTC data...')
    df = load_btc('2022-01-01')
    print(f'Data: {len(df)} rows')

    test_lunar_distance(df)
    test_lunar_nodes(df)
    test_eclipse_proximity(df)
    test_combined_celestial(df)
