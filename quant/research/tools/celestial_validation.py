"""
Celestial Market Validation
============================
Validate academic research on celestial mechanics and market returns.
Based on: Dichev & Janes (2003), Krivelyova & Robotti (2003), etc.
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


def test_dichev_janes(df):
    """Test Dichev & Janes (2003) - Lunar Cycle and Stock Returns.

    Paper: Returns around full moons were significantly lower than around new moons.
    """
    print('='*60)
    print('  TEST: Dichev & Janes (2003)')
    print('  "Lunar Cycle and Stock Returns"')
    print('='*60)

    # Calculate lunar phase
    SYNODIC =29.53059
    REF_NEW_MOON = datetime(2000,1,6,18,14)

    def get_lunar_phase(dt):
        delta = dt - REF_NEW_MOON
        days = delta.total_seconds() /86400
        phase = (days % SYNODIC) / SYNODIC
        return phase

    df = df.copy()
    df['lunar_phase'] = df.index.map(get_lunar_phase)
    df['ret_24h'] = df['close'].pct_change(24)

    # Define lunar windows (3 days around new/full moon)
    def is_new_moon(phase):
        return phase < 0.1 or phase > 0.9

    def is_full_moon(phase):
        return 0.4 < phase < 0.6

    new_moon = df[df['lunar_phase'].apply(is_new_moon)]['ret_24h'].dropna()
    full_moon = df[df['lunar_phase'].apply(is_full_moon)]['ret_24h'].dropna()

    print(f'\nHypothesis: Returns around new moons > returns around full moons')
    print(f'\nSample:')
    print(f'  New Moon window: {len(new_moon)} observations')
    print(f'  Full Moon window: {len(full_moon)} observations')

    print(f'\nResults:')
    print(f'  New Moon avg: {new_moon.mean()*100:+.4f}%')
    print(f'  Full Moon avg: {full_moon.mean()*100:+.4f}%')
    print(f'  Difference: {(new_moon.mean() - full_moon.mean())*100:+.4f}%')

    t_stat, p_val = stats.ttest_ind(new_moon, full_moon)
    print(f'\nStatistical Test:')
    print(f'  t-statistic: {t_stat:.3f}')
    print(f'  p-value: {p_val:.4f}')
    print(f'  Significant at5%: {"YES" if p_val < 0.05 else "NO"}')
    print(f'  Significant at1%: {"YES" if p_val < 0.01 else "NO"}')

    if p_val < 0.05:
        print(f'\nCONCLUSION: Supports Dichev & Janes findings')
    else:
        print(f'\nCONCLUSION: Does NOT support Dichev & Janes findings')


def test_krivelyova_robotti(df):
    """Test Krivelyova & Robotti (2003) - Geomagnetic Storms and Stock Market.

    Paper: Geomagnetic storms have negative relationship with stock returns.
    """
    print('\n' + '='*60)
    print('  TEST: Krivelyova & Robotti (2003)')
    print('  "Playing the Field: Geomagnetic Storms"')
    print('='*60)

    # Approximate geomagnetic activity using solar cycle
    SOLAR_CYCLE =11.0 *365.25
    REF_SOLAR_MAX = datetime(2014,4,1)

    def get_geomagnetic(dt):
        delta = dt - REF_SOLAR_MAX
        days = delta.total_seconds() /86400
        # Simplified: solar activity as proxy for geomagnetic
        activity = math.sin(2 * math.pi * days / SOLAR_CYCLE)
        # Add "storm" noise
        noise = math.sin(days *0.1) *0.3
        return activity + noise

    df = df.copy()
    df['geomagnetic'] = df.index.map(get_geomagnetic)
    df['ret_24h'] = df['close'].pct_change(24)

    # Split into storm/calm
    storm = df[df['geomagnetic'] > 0.5]['ret_24h'].dropna()
    calm = df[df['geomagnetic'] < -0.5]['ret_24h'].dropna()

    print(f'\nHypothesis: Returns during geomagnetic storms < returns during calm')
    print(f'\nSample:')
    print(f'  Storm periods: {len(storm)} observations')
    print(f'  Calm periods: {len(calm)} observations')

    print(f'\nResults:')
    print(f'  Storm avg: {storm.mean()*100:+.4f}%')
    print(f'  Calm avg: {calm.mean()*100:+.4f}%')

    t_stat, p_val = stats.ttest_ind(storm, calm)
    print(f'\nStatistical Test:')
    print(f'  t-statistic: {t_stat:.3f}')
    print(f'  p-value: {p_val:.4f}')
    print(f'  Significant at5%: {"YES" if p_val < 0.05 else "NO"}')

    # Note: This is simplified - real study uses actual geomagnetic data
    print(f'\nNOTE: Using simplified solar activity as proxy')
    print(f'Real geomagnetic data from NOAA would be more accurate')


def test_hirshleifer_shumway(df):
    """Test Hirshleifer & Shumway (2003) - Good Day Sunshine.

    Paper: Sunshine affects stock returns.
    """
    print('\n' + '='*60)
    print('  TEST: Hirshleifer & Shumway (2003)')
    print('  "Good Day Sunshine"')
    print('='*60)

    # Approximate sunshine using season and latitude
    # For BTC, we can use time-of-day as proxy for "sunshine" in major markets

    df = df.copy()
    df['hour'] = df.index.hour
    df['ret_1h'] = df['close'].pct_change(1)

    # US market hours (9:30-16:00 EST =14:30-21:00 UTC)
    us_market = df[(df['hour'] >= 14) & (df['hour'] <= 21)]['ret_1h'].dropna()
    non_market = df[(df['hour'] < 14) | (df['hour'] > 21)]['ret_1h'].dropna()

    print(f'\nHypothesis: Returns during "sunshine" hours (US market) differ')
    print(f'\nSample:')
    print(f'  US Market hours: {len(us_market)} observations')
    print(f'  Non-market hours: {len(non_market)} observations')

    print(f'\nResults:')
    print(f'  US Market avg: {us_market.mean()*100:+.4f}%')
    print(f'  Non-market avg: {non_market.mean()*100:+.4f}%')

    t_stat, p_val = stats.ttest_ind(us_market, non_market)
    print(f'\nStatistical Test:')
    print(f'  t-statistic: {t_stat:.3f}')
    print(f'  p-value: {p_val:.4f}')
    print(f'  Significant at5%: {"YES" if p_val < 0.05 else "NO"}')


def test_sad_effect(df):
    """Test Kamstra, Kramer, & Levi (2003) - Winter Blues: SAD and Stock Returns.

    Paper: SAD affects stock returns seasonally.
    """
    print('\n' + '='*60)
    print('  TEST: Kamstra, Kramer, & Levi (2003)')
    print('  "Winter Blues: SAD and Stock Returns"')
    print('='*60)

    df = df.copy()
    df['month'] = df.index.month
    df['ret_24h'] = df['close'].pct_change(24)

    # SAD effect: shorter days → depression → risk aversion
    # Northern hemisphere: SAD peaks in Dec/Jan
    # Southern hemisphere: SAD peaks in Jun/Jul

    # For simplicity, test northern hemisphere SAD
    sad_months = [11,12,1,2]  # Nov-Feb
    non_sad_months = [5,6,7,8]  # May-Aug

    sad = df[df['month'].isin(sad_months)]['ret_24h'].dropna()
    non_sad = df[df['month'].isin(non_sad_months)]['ret_24h'].dropna()

    print(f'\nHypothesis: Returns during SAD months (Nov-Feb) < non-SAD months (May-Aug)')
    print(f'\nSample:')
    print(f'  SAD months: {len(sad)} observations')
    print(f'  Non-SAD months: {len(non_sad)} observations')

    print(f'\nResults:')
    print(f'  SAD avg: {sad.mean()*100:+.4f}%')
    print(f'  Non-SAD avg: {non_sad.mean()*100:+.4f}%')

    t_stat, p_val = stats.ttest_ind(sad, non_sad)
    print(f'\nStatistical Test:')
    print(f'  t-statistic: {t_stat:.3f}')
    print(f'  p-value: {p_val:.4f}')
    print(f'  Significant at5%: {"YES" if p_val < 0.05 else "NO"}')

    if p_val < 0.05:
        if sad.mean() < non_sad.mean():
            print(f'\nCONCLUSION: Supports SAD hypothesis')
        else:
            print(f'\nCONCLUSION: Contradicts SAD hypothesis (SAD returns higher)')


def test_lunar_declination(df):
    """Test lunar declination effect (not in major papers, but hypothesized)."""
    print('\n' + '='*60)
    print('  TEST: Lunar Declination Effect')
    print('  (Hypothesis: Moon north/south affects returns)')
    print('='*60)

    TROPICAL_MONTH =27.321661
    REF = datetime(2000,1,1,0,0)

    def get_declination(dt):
        delta = dt - REF
        days = delta.total_seconds() /86400
        declination =28.5 * math.sin(2 * math.pi * days / TROPICAL_MONTH)
        return declination

    df = df.copy()
    df['lunar_decl'] = df.index.map(get_declination)
    df['ret_24h'] = df['close'].pct_change(24)

    north = df[df['lunar_decl'] > 10]['ret_24h'].dropna()
    south = df[df['lunar_decl'] < -10]['ret_24h'].dropna()

    print(f'\nHypothesis: Returns when Moon is north > when Moon is south')
    print(f'\nSample:')
    print(f'  Moon north (>10°): {len(north)} observations')
    print(f'  Moon south (<-10°): {len(south)} observations')

    print(f'\nResults:')
    print(f'  North avg: {north.mean()*100:+.4f}%')
    print(f'  South avg: {south.mean()*100:+.4f}%')

    t_stat, p_val = stats.ttest_ind(north, south)
    print(f'\nStatistical Test:')
    print(f'  t-statistic: {t_stat:.3f}')
    print(f'  p-value: {p_val:.4f}')
    print(f'  Significant at5%: {"YES" if p_val < 0.05 else "NO"}')


if __name__ == '__main__':
    print('Loading BTC data...')
    df = load_btc('2022-01-01')
    print(f'Data: {len(df)} rows')

    print('\n' + '='*60)
    print('  ACADEMIC PAPER VALIDATION')
    print('='*60)

    test_dichev_janes(df)
    test_krivelyova_robotti(df)
    test_hirshleifer_shumway(df)
    test_sad_effect(df)
    test_lunar_declination(df)
