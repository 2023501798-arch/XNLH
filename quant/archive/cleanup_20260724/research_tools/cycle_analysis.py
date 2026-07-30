"""
Market Cycle Analysis
=====================
Apply signal processing techniques from physics to find market cycles.
Uses FFT (Fast Fourier Transform) to decompose price into frequency components.
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3
import pandas as pd
import numpy as np
from scipy import signal as sig
from scipy.fft import fft, fftfreq
import matplotlib.pyplot as plt


def load_btc(start='2022-01-01'):
    """Load BTC hourly data."""
    db = sqlite3.connect('D:/XNLH/data/clean_data.db')
    df = pd.read_sql(f'''
        SELECT ts, close FROM ohlc_1h
        WHERE symbol="BTC-BINANCE" AND ts>="{start}" ORDER BY ts
    ''', db)
    db.close()
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    return df


def fft_analysis(df, label='BTC'):
    """Find dominant cycles using FFT."""
    print('='*60)
    print(f'  FFT Cycle Analysis: {label}')
    print('='*60)

    # Prepare data - detrend
    price = df['close'].values
    price_detrended = price - np.linspace(price[0], price[-1], len(price))

    # Apply FFT
    n = len(price_detrended)
    yf = fft(price_detrended)
    xf = fftfreq(n, 1)  # 1 hour spacing

    # Get positive frequencies only
    pos_mask = xf > 0
    freqs = xf[pos_mask]
    periods = 1 / freqs  # Convert frequency to period (in hours)
    amplitudes = 2.0/n * np.abs(yf[pos_mask])

    # Find dominant cycles (top10)
    top_indices = np.argsort(amplitudes)[-10:][::-1]

    print(f'\nDominant Cycles:')
    print(f'  {"Rank":>6} {"Period (h)":>12} {"Period (d)":>12} {"Amplitude":>12}')
    print('  ' + '-'*45)

    for i, idx in enumerate(top_indices):
        period_h = periods[idx]
        period_d = period_h / 24
        amp = amplitudes[idx]
        print(f'  {i+1:>6} {period_h:>12.1f} {period_d:>12.1f} {amp:>12.2f}')

    return freqs, amplitudes, periods


def harmonic_analysis(df, label='BTC'):
    """Analyze harmonic relationships between cycles."""
    print('\n' + '='*60)
    print(f'  Harmonic Analysis: {label}')
    print('='*60)

    price = df['close'].values
    price_detrended = price - np.linspace(price[0], price[-1], len(price))

    n = len(price_detrended)
    yf = fft(price_detrended)
    xf = fftfreq(n, 1)

    pos_mask = xf > 0
    freqs = xf[pos_mask]
    amplitudes = 2.0/n * np.abs(yf[pos_mask])

    # Find fundamental frequency (strongest)
    fundamental_idx = np.argmax(amplitudes)
    fundamental_freq = freqs[fundamental_idx]
    fundamental_period = 1 / fundamental_freq

    print(f'\nFundamental Period: {fundamental_period:.1f} hours ({fundamental_period/24:.1f} days)')

    # Check for harmonic relationships (2x, 3x, 4x, etc.)
    print(f'\nHarmonic Relationships:')
    print(f'  {"Harmonic":>10} {"Expected Period":>15} {"Actual Period":>15} {"Strength":>10}')
    print('  ' + '-'*55)

    for harmonic in [2, 3, 4, 5, 6, 8]:
        expected_period = fundamental_period * harmonic
        # Find closest actual cycle
        period_diffs = np.abs(1/freqs - expected_period)
        closest_idx = np.argmin(period_diffs)
        actual_period = 1/freqs[closest_idx]
        strength = amplitudes[closest_idx] / amplitudes[fundamental_idx]

        print(f'  {harmonic:>10} {expected_period:>15.1f} {actual_period:>15.1f} {strength:>10.2%}')


def golden_ratio_analysis(df, label='BTC'):
    """Analyze golden ratio (1.618) in price movements."""
    print('\n' + '='*60)
    print(f'  Golden Ratio Analysis: {label}')
    print('='*60)

    price = df['close'].values
    PHI = 1.618033988749895

    # Find swing highs and lows
    from scipy.signal import argrelextrema

    # Find local maxima and minima
    window = 24  #24-hour window
    highs_idx = argrelextrema(price, np.greater_equal, order=window)[0]
    lows_idx = argrelextrema(price, np.less_equal, order=window)[0]

    print(f'\nSwing Points Found:')
    print(f'  Highs: {len(highs_idx)}')
    print(f'  Lows: {len(lows_idx)}')

    # Analyze retracement levels
    print(f'\nFibonacci Retracement Levels:')
    for level_name, level in [('0.382', 0.382), ('0.500', 0.500), ('0.618', 0.618), ('0.786', 0.786)]:
        hits = 0
        total = 0

        for i in range(len(lows_idx)-1):
            low1 = price[lows_idx[i]]
            low2 = price[lows_idx[i+1]]
            high_between = price[lows_idx[i]:lows_idx[i+1]+1].max()

            # Calculate retracement
            range_size = high_between - low1
            target = high_between - range_size * level

            # Check if price touched this level
            prices_between = price[lows_idx[i]:lows_idx[i+1]+1]
            if np.any(np.abs(prices_between - target) / target < 0.01):  #1% tolerance
                hits += 1
            total += 1

        if total > 0:
            hit_rate = hits / total
            print(f'  {level_name}: {hits}/{total} ({hit_rate*100:.1f}%)')

    # Analyze time cycles using golden ratio
    print(f'\nTime Cycles (Golden Ratio):')
    cycle_lengths = []
    for i in range(len(highs_idx)-1):
        cycle_len = highs_idx[i+1] - highs_idx[i]
        cycle_lengths.append(cycle_len)

    if cycle_lengths:
        avg_cycle = np.mean(cycle_lengths)
        print(f'  Average cycle: {avg_cycle:.1f} hours ({avg_cycle/24:.1f} days)')
        print(f'  Golden cycle (x PHI): {avg_cycle*PHI:.1f} hours ({avg_cycle*PHI/24:.1f} days)')
        print(f'  Golden cycle (x PHI^2): {avg_cycle*PHI**2:.1f} hours ({avg_cycle*PHI**2/24:.1f} days)')

        # Check if actual cycles follow golden ratio
        golden_cycles = [avg_cycle * PHI**i for i in range(1, 4)]
        print(f'\n  Actual cycles near golden ratios:')
        for gc in golden_cycles:
            nearby = [c for c in cycle_lengths if abs(c - gc) / gc < 0.2]  #20% tolerance
            if nearby:
                print(f'    Near {gc:.1f}h: {len(nearby)} cycles')


def wave_analysis(df, label='BTC'):
    """Analyze price as wave patterns."""
    print('\n' + '='*60)
    print(f'  Wave Pattern Analysis: {label}')
    print('='*60)

    price = df['close'].values
    ret = np.diff(np.log(price))

    # Autocorrelation to find repeating patterns
    max_lag = 168  #7 days
    autocorr = [np.corrcoef(ret[:-lag], ret[lag:])[0,1] for lag in range(1, max_lag+1)]

    # Find peaks in autocorrelation (repeating patterns)
    peaks = []
    for i in range(1, len(autocorr)-1):
        if autocorr[i] > autocorr[i-1] and autocorr[i] > autocorr[i+1] and autocorr[i] > 0.02:
            peaks.append((i+1, autocorr[i]))

    print(f'\nRepeating Patterns (Autocorrelation Peaks):')
    print(f'  {"Lag (h)":>10} {"Lag (d)":>10} {"Correlation":>12}')
    print('  ' + '-'*35)

    for lag, corr in sorted(peaks, key=lambda x: -x[1])[:10]:
        print(f'  {lag:>10} {lag/24:>10.1f} {corr:>12.4f}')

    # Check for Elliott Wave patterns (5-wave impulse, 3-wave correction)
    print(f'\nElliott Wave Structure:')
    print(f'  Looking for5-wave impulse +3-wave correction patterns...')

    # Simplified Elliott Wave detection
    from scipy.signal import argrelextrema

    window = 12
    highs = argrelextrema(price, np.greater_equal, order=window)[0]
    lows = argrelextrema(price, np.less_equal, order=window)[0]

    # Combine and sort swing points
    swings = [(i, 'H', price[i]) for i in highs] + [(i, 'L', price[i]) for i in lows]
    swings.sort(key=lambda x: x[0])

    # Look for5-wave sequences
    wave5_count = 0
    for i in range(len(swings)-4):
        if len(set(s[1] for s in swings[i:i+5])) == 1:  # All same type
            continue
        # Check for alternating pattern
        types = [s[1] for s in swings[i:i+5]]
        if types[0] == 'L' and types == ['L', 'H', 'L', 'H', 'L']:
            wave5_count += 1
        elif types[0] == 'H' and types == ['H', 'L', 'H', 'L', 'H']:
            wave5_count += 1

    print(f'  Found {wave5_count} potential5-wave patterns')


def planetary_cycles(df, label='BTC'):
    """Analyze common planetary cycle periods."""
    print('\n' + '='*60)
    print(f'  Planetary Cycle Analysis: {label}')
    print('='*60)

    # Common planetary periods (in days)
    planets = {
        'Moon': 27.3,      # Lunar month
        'Mercury': 87.97,
        'Venus': 224.7,
        'Earth': 365.25,
        'Mars': 686.98,
        'Jupiter': 4332.59,
        'Saturn': 10759.22,
    }

    # Check if market has cycles at these periods
    price = df['close'].values
    n = len(price)
    yf = fft(price - np.mean(price))
    xf = fftfreq(n, 1/24)  # in hours

    pos_mask = xf > 0
    freqs = xf[pos_mask]
    amplitudes = 2.0/n * np.abs(yf[pos_mask])

    print(f'\nChecking planetary cycle periods:')
    print(f'  {"Planet":>10} {"Period (d)":>12} {"Period (h)":>12} {"Nearby Strength":>15}')
    print('  ' + '-'*50)

    for planet, period_d in planets.items():
        period_h = period_d *24

        # Find closest frequency
        target_freq = 1/period_h
        freq_diffs = np.abs(freqs - target_freq)
        closest_idx = np.argmin(freq_diffs)

        strength = amplitudes[closest_idx]
        nearby_strength = amplitudes[max(0,closest_idx-2):closest_idx+3].mean()

        print(f'  {planet:>10} {period_d:>12.1f} {period_h:>12.1f} {nearby_strength:>15.2f}')


if __name__ == '__main__':
    print('Loading BTC data...')
    df = load_btc('2022-01-01')
    print(f'Data: {len(df)} rows, {df.index[0]} to {df.index[-1]}')

    # Run analyses
    fft_analysis(df)
    harmonic_analysis(df)
    golden_ratio_analysis(df)
    wave_analysis(df)
    planetary_cycles(df)
