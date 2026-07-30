"""
Cosmic & Natural Law Analysis
==============================
Analyze celestial and natural cycles that may influence markets.
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import math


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


def analyze_lunar_cycles(df):
    """Analyze lunar phase influence on markets."""
    print('='*60)
    print('  LUNAR CYCLE ANALYSIS')
    print('='*60)

    # Calculate lunar phase for each day
    # Synodic period:29.53059 days
    SYNODIC =29.53059

    # Reference new moon: January6,200018:14 UTC
    REF_NEW_MOON = datetime(2000,1,6,18,14)

    df = df.copy()
    df['date'] = df.index.date

    # Calculate lunar phase
    def get_lunar_phase(dt):
        delta = dt - REF_NEW_MOON
        days = delta.total_seconds() /86400
        phase = (days % SYNODIC) / SYNODIC
        return phase

    df['lunar_phase'] = df.index.map(get_lunar_phase)

    # Define lunar phases
    def phase_name(phase):
        if phase <0.125:
            return 'New Moon'
        elif phase <0.25:
            return 'Waxing Crescent'
        elif phase <0.375:
            return 'First Quarter'
        elif phase <0.5:
            return 'Waxing Gibbous'
        elif phase <0.625:
            return 'Full Moon'
        elif phase <0.75:
            return 'Waning Gibbous'
        elif phase <0.875:
            return 'Last Quarter'
        else:
            return 'Waning Crescent'

    df['lunar_phase_name'] = df['lunar_phase'].apply(phase_name)
    df['ret_1h'] = df['close'].pct_change(1)
    df['ret_24h'] = df['close'].pct_change(24)

    # Analyze returns by lunar phase
    print(f'\nReturns by Lunar Phase:')
    print(f'  {"Phase":>20} {"Avg 1h":>10} {"Avg 24h":>10} {"Win%":>8} {"Count":>8}')
    print('  ' + '-'*60)

    for phase in ['New Moon', 'Waxing Crescent', 'First Quarter', 'Waxing Gibbous',
                  'Full Moon', 'Waning Gibbous', 'Last Quarter', 'Waning Crescent']:
        subset = df[df['lunar_phase_name'] == phase]
        if len(subset) < 100:
            continue

        avg_1h = subset['ret_1h'].mean()
        avg_24h = subset['ret_24h'].mean()
        win_rate = (subset['ret_1h'] > 0).mean()

        print(f'  {phase:>20} {avg_1h*100:>9.4f}% {avg_24h*100:>9.4f}% {win_rate*100:>7.1f}% {len(subset):>8}')

    # New Moon vs Full Moon
    new_moon = df[df['lunar_phase_name'] == 'New Moon']['ret_24h'].dropna()
    full_moon = df[df['lunar_phase_name'] == 'Full Moon']['ret_24h'].dropna()

    if len(new_moon) > 0 and len(full_moon) > 0:
        from scipy import stats
        t_stat, p_val = stats.ttest_ind(new_moon, full_moon)
        print(f'\nNew Moon vs Full Moon:')
        print(f'  New Moon avg: {new_moon.mean()*100:+.4f}%')
        print(f'  Full Moon avg: {full_moon.mean()*100:+.4f}%')
        print(f'  t-test: t={t_stat:.2f}, p={p_val:.4f}')


def analyze_lunar_declination(df):
    """Analyze lunar declination (north/south of equator)."""
    print('\n' + '='*60)
    print('  LUNAR DECLINATION ANALYSIS')
    print('='*60)

    # Lunar declination cycle:27.32 days
    # Maximum declination: ±28.5°
    TROPICAL_MONTH =27.321661

    REF = datetime(2000,1,1,0,0)  # Reference point

    def get_declination(dt):
        delta = dt - REF
        days = delta.total_seconds() /86400
        # Simplified sinusoidal approximation
        declination =28.5 * math.sin(2 * math.pi * days / TROPICAL_MONTH)
        return declination

    df = df.copy()
    df['lunar_decl'] = df.index.map(get_declination)
    df['ret_1h'] = df['close'].pct_change(1)
    df['ret_24h'] = df['close'].pct_change(24)

    # Split into north/south
    df['decl_region'] = np.where(df['lunar_decl'] > 0, 'North', 'South')

    print(f'\nLunar Declination (North vs South of Equator):')
    for region in ['North', 'South']:
        subset = df[df['decl_region'] == region]
        print(f'  {region}: avg_1h={subset["ret_1h"].mean()*100:+.4f}%, avg_24h={subset["ret_24h"].mean()*100:+.4f}%')

    # Extreme declination
    df['abs_decl'] = df['lunar_decl'].abs()
    high_decl = df[df['abs_decl'] > 20]  # Near maximum
    low_decl = df[df['abs_decl'] < 10]   # Near zero

    print(f'\nExtreme Declination:')
    print(f'  High (>20°): avg_24h={high_decl["ret_24h"].mean()*100:+.4f}%')
    print(f'  Low (<10°): avg_24h={low_decl["ret_24h"].mean()*100:+.4f}%')


def analyze_solar_cycles(df):
    """Analyze solar activity cycles."""
    print('\n' + '='*60)
    print('  SOLAR CYCLE ANALYSIS')
    print('='*60)

    # Solar cycle: ~11 years
    # We can approximate solar activity using a sine wave
    # Solar maximum: ~2001, ~2014, ~2025
    # Solar minimum: ~2008, ~2019

    SOLAR_CYCLE =11.0 *365.25  # days
    REF_SOLAR_MAX = datetime(2014,4,1)  # Approximate last solar maximum

    def get_solar_activity(dt):
        delta = dt - REF_SOLAR_MAX
        days = delta.total_seconds() /86400
        # Simplified sine wave
        activity = math.sin(2 * math.pi * days / SOLAR_CYCLE)
        return activity

    df = df.copy()
    df['solar_activity'] = df.index.map(get_solar_activity)
    df['ret_24h'] = df['close'].pct_change(24)

    # Split into high/low solar activity
    df['solar_phase'] = np.where(df['solar_activity'] > 0, 'High', 'Low')

    print(f'\nSolar Activity (High vs Low):')
    for phase in ['High', 'Low']:
        subset = df[df['solar_phase'] == phase]
        print(f'  {phase}: avg_24h={subset["ret_24h"].mean()*100:+.4f}%, volatility={subset["ret_24h"].std()*100:.4f}%')


def analyze_seasons(df):
    """Analyze seasonal patterns (equinoxes, solstices)."""
    print('\n' + '='*60)
    print('  SEASONAL ANALYSIS')
    print('='*60)

    df = df.copy()
    df['month'] = df.index.month
    df['ret_24h'] = df['close'].pct_change(24)

    # Define seasons (Northern Hemisphere)
    def get_season(month):
        if month in [3,4,5]:
            return 'Spring'
        elif month in [6,7,8]:
            return 'Summer'
        elif month in [9,10,11]:
            return 'Autumn'
        else:
            return 'Winter'

    df['season'] = df['month'].apply(get_season)

    print(f'\nSeasonal Returns:')
    print(f'  {"Season":>10} {"Avg 24h":>10} {"Volatility":>12} {"Win%":>8}')
    print('  ' + '-'*45)

    for season in ['Spring', 'Summer', 'Autumn', 'Winter']:
        subset = df[df['season'] == season]
        avg_ret = subset['ret_24h'].mean()
        vol = subset['ret_24h'].std()
        win_rate = (subset['ret_24h'] > 0).mean()
        print(f'  {season:>10} {avg_ret*100:>9.4f}% {vol*100:>11.4f}% {win_rate*100:>7.1f}%')

    # Equinoxes and Solstices
    print(f'\nEquinox/Solstice Analysis:')
    print(f'  (Returns in the2 weeks around each event)')

    # Approximate dates (varies each year)
    events = {
        'Spring Equinox': (3,20),    # March20
        'Summer Solstice': (6,21),   # June21
        'Autumn Equinox': (9,22),    # September22
        'Winter Solstice': (12,21),  # December21
    }

    for event_name, (month, day) in events.items():
        event_dates = []
        for year in range(2022,2027):
            try:
                event_date = datetime(year, month, day)
                event_dates.append(event_date)
            except:
                pass

        # Get returns in2-week window around each event
        returns = []
        for ed in event_dates:
            window_start = ed - timedelta(days=7)
            window_end = ed + timedelta(days=7)
            window_data = df[(df.index >= window_start) & (df.index <= window_end)]
            if len(window_data) > 0:
                returns.append(window_data['ret_24h'].mean())

        if returns:
            avg_ret = np.mean(returns)
            print(f'  {event_name:>20}: {avg_ret*100:+.4f}%')


def analyze_geomagnetic(df):
    """Analyze geomagnetic storm effects."""
    print('\n' + '='*60)
    print('  GEOMAGNETIC ANALYSIS')
    print('='*60)

    # Geomagnetic storms are caused by solar wind
    # They tend to happen more during solar maximum
    # We can approximate using a combination of solar cycle + random

    # For now, use a simplified model
    # Real data would come from NOAA Space Weather API

    print(f'\nNote: Using simplified solar wind model')
    print(f'Real geomagnetic data requires NOAA API')

    # Approximate: higher solar activity = more storms
    SOLAR_CYCLE =11.0 *365.25
    REF_SOLAR_MAX = datetime(2014,4,1)

    def get_geomagnetic(dt):
        delta = dt - REF_SOLAR_MAX
        days = delta.total_seconds() /86400
        # Base solar activity
        base = math.sin(2 * math.pi * days / SOLAR_CYCLE)
        # Add some "storm" noise
        noise = math.sin(days *0.1) *0.3
        return base + noise

    df = df.copy()
    df['geomagnetic'] = df.index.map(get_geomagnetic)
    df['ret_24h'] = df['close'].pct_change(24)

    # High vs low geomagnetic activity
    df['geo_phase'] = np.where(df['geomagnetic'] > 0.5, 'Storm', 'Calm')

    print(f'\nGeomagnetic Activity:')
    for phase in ['Storm', 'Calm']:
        subset = df[df['geo_phase'] == phase]
        if len(subset) > 0:
            print(f'  {phase}: avg_24h={subset["ret_24h"].mean()*100:+.4f}%, n={len(subset)}')


def analyze_cosmic_rays(df):
    """Analyze cosmic ray effects."""
    print('\n' + '='*60)
    print('  COSMIC RAY ANALYSIS')
    print('='*60)

    # Cosmic rays are inversely correlated with solar activity
    # More cosmic rays during solar minimum
    # Some theories suggest cosmic rays affect mood/weather

    SOLAR_CYCLE =11.0 *365.25
    REF_SOLAR_MAX = datetime(2014,4,1)

    def get_cosmic_rays(dt):
        delta = dt - REF_SOLAR_MAX
        days = delta.total_seconds() /86400
        # Inverse of solar activity
        activity = -math.sin(2 * math.pi * days / SOLAR_CYCLE)
        return activity

    df = df.copy()
    df['cosmic_rays'] = df.index.map(get_cosmic_rays)
    df['ret_24h'] = df['close'].pct_change(24)

    # High vs low cosmic ray flux
    df['cosmic_phase'] = np.where(df['cosmic_rays'] > 0.5, 'High', 'Low')

    print(f'\nCosmic Ray Flux:')
    for phase in ['High', 'Low']:
        subset = df[df['cosmic_phase'] == phase]
        if len(subset) > 0:
            print(f'  {phase}: avg_24h={subset["ret_24h"].mean()*100:+.4f}%, n={len(subset)}')


def analyze_galactic_position(df):
    """Analyze solar system's position in galaxy."""
    print('\n' + '='*60)
    print('  GALACTIC POSITION ANALYSIS')
    print('='*60)

    # Solar system orbits Milky Way every ~225-250 million years
    # Too long to have market impact
    # But we can look at shorter cycles

    # Galactic plane crossing: ~every60 million years
    # Also too long

    # What about shorter cosmic cycles?
    # - Precession of equinoxes: ~25,772 years
    # - Earth's orbital eccentricity: ~100,000 years
    # - None of these are relevant for markets

    print(f'\nGalactic cycles are too long for market analysis')
    print(f'Solar orbit: ~225 million years')
    print(f'Galactic plane crossing: ~60 million years')
    print(f'Precession: ~25,772 years')

    print(f'\nConclusion: Galactic position does not affect markets')


def analyze_earth_cycles(df):
    """Analyze Earth's own cycles."""
    print('\n' + '='*60)
    print('  EARTH CYCLE ANALYSIS')
    print('='*60)

    df = df.copy()
    df['day_of_year'] = df.index.dayofyear
    df['ret_24h'] = df['close'].pct_change(24)

    # Split year into quarters
    df['quarter'] = pd.cut(df['day_of_year'], bins=[0,91,182,273,366],
                           labels=['Q1','Q2','Q3','Q4'])

    print(f'\nQuarterly Returns:')
    for q in ['Q1','Q2','Q3','Q4']:
        subset = df[df['quarter'] == q]
        if len(subset) > 0:
            print(f'  {q}: avg_24h={subset["ret_24h"].mean()*100:+.4f}%')

    # Monthly returns
    df['month'] = df.index.month
    print(f'\nMonthly Returns:')
    months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
    for i, month_name in enumerate(months,1):
        subset = df[df['month'] == i]
        if len(subset) > 0:
            print(f'  {month_name}: avg_24h={subset["ret_24h"].mean()*100:+.4f}%')


if __name__ == '__main__':
    print('Loading BTC data...')
    df = load_btc('2022-01-01')
    print(f'Data: {len(df)} rows')

    analyze_lunar_cycles(df)
    analyze_lunar_declination(df)
    analyze_solar_cycles(df)
    analyze_seasons(df)
    analyze_geomagnetic(df)
    analyze_cosmic_rays(df)
    analyze_galactic_position(df)
    analyze_earth_cycles(df)
