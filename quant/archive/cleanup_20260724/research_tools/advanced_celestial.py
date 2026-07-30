"""
Advanced Celestial Mechanics Research
======================================
Research more sophisticated astronomical patterns.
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


def load_btc(start='2020-01-01'):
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


def calculate_jupiter_saturn_conjunction(dt):
    """
    Jupiter-Saturn conjunction cycle.

    Period: 19.86 years (7253.5 days)
    Last conjunctions: 2000, 2020, next: 2040

    Historical market events at conjunctions:
    - 1961: Bull market peak
    - 1981: Bear market / recession
    - 2000: Dot-com bubble burst
    - 2020: COVID crash & recovery
    """
    CONJUNCTION_CYCLE = 19.86 * 365.25  # days
    REF = datetime(2000, 5, 28, 0, 0)  # Last conjunction

    delta = dt - REF
    days = delta.total_seconds() / 86400
    phase = (days % CONJUNCTION_CYCLE) / CONJUNCTION_CYCLE
    # Phase: 0 = conjunction, 0.5 = opposition
    return phase


def calculate_planetary_aspects(dt):
    """
    Calculate major planetary aspects.

    Aspects:
    - Conjunction (0°): Planets align
    - Opposition (180°): Planets opposite
    - Trine (120°): Harmonious
    - Square (90°): Tension
    """
    # Simplified: use multiple planetary periods
    periods = {
        'jupiter': 4332.59,    # days
        'saturn': 10759.22,
        'uranus': 30688.5,
        'neptune': 60182.0,
    }

    REF = datetime(2000, 1, 1, 0, 0)

    aspects = {}
    for planet, period in periods.items():
        delta = dt - REF
        days = delta.total_seconds() / 86400
        phase = (days % period) / period
        aspects[planet] = phase * 360  # degrees

    return aspects


def calculate_retrograde(dt, planet='mercury'):
    """
    Calculate retrograde motion.

    Mercury retrograde: ~3 times per year, ~3 weeks each
    Venus retrograde: every 18 months, ~6 weeks
    Mars retrograde: every 2 years, ~2 months
    """
    # Simplified retrograde periods
    retrogrades = {
        'mercury': {
            'period': 87.97,  # days
            'retrograde_duration': 21,  # days
            'retrograde_fraction': 21 / 87.97,
        },
        'venus': {
            'period': 224.7,
            'retrograde_duration': 42,
            'retrograde_fraction': 42 / 224.7,
        },
        'mars': {
            'period': 686.98,
            'retrograde_duration': 60,
            'retrograde_fraction': 60 / 686.98,
        },
    }

    if planet not in retrogrades:
        return False

    info = retrogrades[planet]
    REF = datetime(2000, 1, 1, 0, 0)

    delta = dt - REF
    days = delta.total_seconds() / 86400
    phase = (days % info['period']) / info['period']

    # Retrograde happens at specific phase ranges
    # Simplified: retrograde around phase 0.5
    retrograde_start = 0.5 - info['retrograde_fraction'] / 2
    retrograde_end = 0.5 + info['retrograde_fraction'] / 2

    return retrograde_start <= phase <= retrograde_end


def calculate_lunar_standstill(dt):
    """
    Lunar standstill cycle.

    The Moon's declination varies between ±18.5° and ±28.5°
    over an 18.6-year cycle (6798.4 days).

    Major standstill: Moon reaches ±28.5° (max declination)
    Minor standstill: Moon reaches ±18.5° (min declination)

    Last major standstill: 2006, 2025
    Last minor standstill: 2015
    """
    NODAL_CYCLE = 6798.4  # days
    REF = datetime(2006, 3, 22, 0, 0)  # Last major standstill

    delta = dt - REF
    days = delta.total_seconds() / 86400
    phase = (days % NODAL_CYCLE) / NODAL_CYCLE

    # Phase: 0 = major standstill, 0.5 = minor standstill
    # Declination amplitude varies between 18.5° and 28.5°
    amplitude = 18.5 + 10 * math.cos(2 * math.pi * phase)

    return amplitude, phase


def calculate_saros_cycle(dt):
    """
    Saros cycle: Eclipse cycle of 18 years 11 days (6585.3 days).

    Each Saros produces similar eclipses.
    """
    SAROS_CYCLE = 6585.3  # days
    REF = datetime(2000, 1, 1, 0, 0)

    delta = dt - REF
    days = delta.total_seconds() / 86400
    phase = (days % SAROS_CYCLE) / SAROS_CYCLE

    return phase


def calculate_metonic_cycle(dt):
    """
    Metonic cycle: 19 years (6939.7 days).

    After one Metonic cycle, lunar phases repeat on the same days.
    """
    METONIC_CYCLE = 6939.7  # days
    REF = datetime(2000, 1, 1, 0, 0)

    delta = dt - REF
    days = delta.total_seconds() / 86400
    phase = (days % METONIC_CYCLE) / METONIC_CYCLE

    return phase


def calculate_galactic_alignment(dt):
    """
    Galactic center alignment.

    Sun aligns with galactic center (~26.5° Sagittarius) around Dec 18-19 each year.
    """
    # Galactic center: ~26.5° Sagittarius = ~266° ecliptic longitude
    GALACTIC_CENTER = 266.0  # degrees

    # Sun's position (simplified): moves ~1° per day
    REF = datetime(2000, 1, 1, 0, 0)  # Sun at ~280° (Capricorn)
    SUN_SPEED = 360.0 / 365.25  # degrees per day

    delta = dt - REF
    days = delta.total_seconds() / 86400
    sun_position = (280 + SUN_SPEED * days) % 360

    # Distance to galactic center
    distance = min(abs(sun_position - GALACTIC_CENTER),
                   360 - abs(sun_position - GALACTIC_CENTER))

    # Alignment: distance < 10°
    aligned = distance < 10

    return aligned, distance


def test_jupiter_saturn(df):
    """Test Jupiter-Saturn conjunction cycle."""
    print('=' * 60)
    print('  JUPITER-SATURN CONJUNCTION CYCLE')
    print('=' * 60)

    df = df.copy()
    df['js_phase'] = df.index.map(calculate_jupiter_saturn_conjunction)
    df['ret_24h'] = df['close'].pct_change(24)

    # Split into phases
    conjunction = df[(df['js_phase'] < 0.1) | (df['js_phase'] > 0.9)]['ret_24h'].dropna()
    opposition = df[(df['js_phase'] > 0.4) & (df['js_phase'] < 0.6)]['ret_24h'].dropna()
    other = df[(df['js_phase'] >= 0.1) & (df['js_phase'] <= 0.4)]['ret_24h'].dropna()

    print(f'\nReturns by Jupiter-Saturn Phase:')
    print(f'  Conjunction (0°): {conjunction.mean() * 100:+.4f}% (n={len(conjunction)})')
    print(f'  Opposition (180°): {opposition.mean() * 100:+.4f}% (n={len(opposition)})')
    print(f'  Other: {other.mean() * 100:+.4f}% (n={len(other)})')

    t_stat, p_val = stats.ttest_ind(conjunction, opposition)
    print(f'\nt-test (Conjunction vs Opposition):')
    print(f'  t-statistic: {t_stat:.3f}')
    print(f'  p-value: {p_val:.4f}')
    print(f'  Significant at 5%: {"YES" if p_val < 0.05 else "NO"}')


def test_retrograde(df):
    """Test Mercury retrograde effect."""
    print('\n' + '=' * 60)
    print('  MERCURY RETROGRADE')
    print('=' * 60)

    df = df.copy()
    df['mercury_retro'] = df.index.map(lambda x: calculate_retrograde(x, 'mercury'))
    df['ret_24h'] = df['close'].pct_change(24)

    retrograde = df[df['mercury_retro']]['ret_24h'].dropna()
    direct = df[~df['mercury_retro']]['ret_24h'].dropna()

    print(f'\nReturns by Mercury Retrograde:')
    print(f'  Retrograde: {retrograde.mean() * 100:+.4f}% (n={len(retrograde)})')
    print(f'  Direct: {direct.mean() * 100:+.4f}% (n={len(direct)})')

    t_stat, p_val = stats.ttest_ind(retrograde, direct)
    print(f'\nt-test (Retrograde vs Direct):')
    print(f'  t-statistic: {t_stat:.3f}')
    print(f'  p-value: {p_val:.4f}')
    print(f'  Significant at 5%: {"YES" if p_val < 0.05 else "NO"}')


def test_lunar_standstill(df):
    """Test lunar standstill cycle."""
    print('\n' + '=' * 60)
    print('  LUNAR STANDSTILL CYCLE')
    print('=' * 60)

    df = df.copy()
    df['standstill_amp'] = df.index.map(lambda x: calculate_lunar_standstill(x)[0])
    df['ret_24h'] = df['close'].pct_change(24)

    # Major standstill (amplitude > 26°)
    major = df[df['standstill_amp'] > 26]['ret_24h'].dropna()
    # Minor standstill (amplitude < 20°)
    minor = df[df['standstill_amp'] < 20]['ret_24h'].dropna()

    print(f'\nReturns by Lunar Standstill:')
    print(f'  Major Standstill (amp>26°): {major.mean() * 100:+.4f}% (n={len(major)})')
    print(f'  Minor Standstill (amp<20°): {minor.mean() * 100:+.4f}% (n={len(minor)})')

    if len(major) > 50 and len(minor) > 50:
        t_stat, p_val = stats.ttest_ind(major, minor)
        print(f'\nt-test (Major vs Minor):')
        print(f'  t-statistic: {t_stat:.3f}')
        print(f'  p-value: {p_val:.4f}')
        print(f'  Significant at 5%: {"YES" if p_val < 0.05 else "NO"}')


def test_galactic_alignment(df):
    """Test galactic center alignment."""
    print('\n' + '=' * 60)
    print('  GALACTIC CENTER ALIGNMENT')
    print('=' * 60)

    df = df.copy()
    df['galactic'] = df.index.map(lambda x: calculate_galactic_alignment(x)[0])
    df['ret_24h'] = df['close'].pct_change(24)

    aligned = df[df['galactic']]['ret_24h'].dropna()
    not_aligned = df[~df['galactic']]['ret_24h'].dropna()

    print(f'\nReturns by Galactic Alignment:')
    print(f'  Aligned (Dec 18-19): {aligned.mean() * 100:+.4f}% (n={len(aligned)})')
    print(f'  Not Aligned: {not_aligned.mean() * 100:+.4f}% (n={len(not_aligned)})')

    if len(aligned) > 50 and len(not_aligned) > 50:
        t_stat, p_val = stats.ttest_ind(aligned, not_aligned)
        print(f'\nt-test (Aligned vs Not):')
        print(f'  t-statistic: {t_stat:.3f}')
        print(f'  p-value: {p_val:.4f}')
        print(f'  Significant at 5%: {"YES" if p_val < 0.05 else "NO"}')


def test_saros_metonic(df):
    """Test Saros and Metonic cycles."""
    print('\n' + '=' * 60)
    print('  SAROS & METONIC CYCLES')
    print('=' * 60)

    df = df.copy()
    df['saros'] = df.index.map(calculate_saros_cycle)
    df['metonic'] = df.index.map(calculate_metonic_cycle)
    df['ret_24h'] = df['close'].pct_change(24)

    # Check if returns cluster at specific phases
    print(f'\nSaros Cycle Phase Returns:')
    for phase_range in [(0, 0.1), (0.25, 0.35), (0.5, 0.6), (0.75, 0.85)]:
        subset = df[(df['saros'] >= phase_range[0]) & (df['saros'] < phase_range[1])]['ret_24h'].dropna()
        if len(subset) > 50:
            print(f'  Phase {phase_range[0]:.1f}-{phase_range[1]:.1f}: {subset.mean() * 100:+.4f}% (n={len(subset)})')

    print(f'\nMetonic Cycle Phase Returns:')
    for phase_range in [(0, 0.1), (0.25, 0.35), (0.5, 0.6), (0.75, 0.85)]:
        subset = df[(df['metonic'] >= phase_range[0]) & (df['metonic'] < phase_range[1])]['ret_24h'].dropna()
        if len(subset) > 50:
            print(f'  Phase {phase_range[0]:.1f}-{phase_range[1]:.1f}: {subset.mean() * 100:+.4f}% (n={len(subset)})')


if __name__ == '__main__':
    print('Loading BTC data...')
    df = load_btc('2020-01-01')
    print(f'Data: {len(df)} rows')

    test_jupiter_saturn(df)
    test_retrograde(df)
    test_lunar_standstill(df)
    test_galactic_alignment(df)
    test_saros_metonic(df)
