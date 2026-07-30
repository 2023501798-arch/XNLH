"""
Golden Ratio & Elliott Wave Deep Analysis
==========================================
Analyze Fibonacci and wave structures in market.
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3
import pandas as pd
import numpy as np
from scipy.signal import argrelextrema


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


def analyze_fibonacci_retracement(df):
    """Deep analysis of Fibonacci retracement levels."""
    print('='*60)
    print('  FIBONACCI RETRACEMENT ANALYSIS')
    print('='*60)

    price = df['close'].values
    PHI = 1.618033988749895

    # Find swing points at different scales
    for window in [12, 24, 48, 72, 168]:
        highs_idx = argrelextrema(price, np.greater_equal, order=window)[0]
        lows_idx = argrelextrema(price, np.less_equal, order=window)[0]

        print(f'\n--- Window: {window}h ({window/24:.1f} days) ---')
        print(f'  Highs: {len(highs_idx)}, Lows: {len(lows_idx)}')

        # Analyze retracement from lows to highs
        retracements = {0.236: [], 0.382: [], 0.500: [], 0.618: [], 0.786: [], 1.000: [], 1.272: [], 1.618: []}

        for i in range(len(lows_idx)-1):
            low_idx = lows_idx[i]
            # Find next high after this low
            next_highs = highs_idx[highs_idx > low_idx]
            if len(next_highs) == 0:
                continue
            high_idx = next_highs[0]

            low_price = price[low_idx]
            high_price = price[high_idx]
            range_size = high_price - low_price

            if range_size <= 0:
                continue

            # Find where price went after the high
            end_idx = min(high_idx + window*2, len(price))
            prices_after = price[high_idx:end_idx]

            for level, targets in retracements.items():
                target_price = high_price - range_size * level
                # Check if price touched this level
                if np.any(np.abs(prices_after - target_price) / target_price < 0.005):  #0.5% tolerance
                    targets.append(1)
                else:
                    targets.append(0)

        print(f'  Retracement Hit Rates:')
        for level, hits in retracements.items():
            if hits:
                hit_rate = sum(hits) / len(hits)
                print(f'    {level*100:>6.1f}%: {sum(hits)}/{len(hits)} ({hit_rate*100:.1f}%)')


def analyze_fibonacci_extensions(df):
    """Analyze Fibonacci extensions (beyond100%)."""
    print('\n' + '='*60)
    print('  FIBONACCI EXTENSION ANALYSIS')
    print('='*60)

    price = df['close'].values

    window = 24
    highs_idx = argrelextrema(price, np.greater_equal, order=window)[0]
    lows_idx = argrelextrema(price, np.less_equal, order=window)[0]

    extensions = {1.272: [], 1.618: [], 2.000: [], 2.618: [], 3.618: []}

    for i in range(len(lows_idx)-1):
        low_idx = lows_idx[i]
        next_highs = highs_idx[highs_idx > low_idx]
        if len(next_highs) == 0:
            continue
        high_idx = next_highs[0]

        low_price = price[low_idx]
        high_price = price[high_idx]
        range_size = high_price - low_price

        if range_size <= 0:
            continue

        # Find where price went after the high
        end_idx = min(high_idx + window*3, len(price))
        prices_after = price[high_idx:end_idx]

        for level, targets in extensions.items():
            target_price = high_price + range_size * (level - 1)
            # Check if price touched this level
            if np.any(np.abs(prices_after - target_price) / target_price < 0.01):  #1% tolerance
                targets.append(1)
            else:
                targets.append(0)

    print(f'\nExtension Hit Rates:')
    for level, hits in extensions.items():
        if hits:
            hit_rate = sum(hits) / len(hits)
            print(f'  {level*100:>6.1f}%: {sum(hits)}/{len(hits)} ({hit_rate*100:.1f}%)')


def analyze_fibonacci_time_zones(df):
    """Analyze Fibonacci time zones."""
    print('\n' + '='*60)
    print('  FIBONACCI TIME ZONES')
    print('='*60)

    price = df['close'].values
    FIB_NUMS = [1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, 233]

    window = 24
    highs_idx = argrelextrema(price, np.greater_equal, order=window)[0]
    lows_idx = argrelextrema(price, np.less_equal, order=window)[0]

    # Combine all swing points
    all_swings = sorted(list(highs_idx) + list(lows_idx))

    print(f'\nFibonacci Time Intervals Between Swings:')
    print(f'  {"Fib Number":>12} {"Hours":>8} {"Days":>8} {"Count":>8} {"Expected":>10} {"Actual%":>10}')
    print('  ' + '-'*60)

    # Count intervals that match Fibonacci numbers
    intervals = []
    for i in range(len(all_swings)-1):
        interval = all_swings[i+1] - all_swings[i]
        intervals.append(interval)

    total_intervals = len(intervals)
    for fib in FIB_NUMS:
        fib_hours = fib * 24  # Convert days to hours
        # Count intervals close to this Fibonacci number
        count = sum(1 for iv in intervals if abs(iv - fib_hours) / fib_hours < 0.2)  #20% tolerance
        expected = total_intervals / len(FIB_NUMS)
        actual_pct = count / total_intervals * 100

        print(f'  {fib:>12} {fib_hours:>8} {fib:>8} {count:>8} {expected:>10.1f} {actual_pct:>9.1f}%')


def analyze_elliott_waves(df):
    """Analyze Elliott Wave patterns."""
    print('\n' + '='*60)
    print('  ELLIOTT WAVE ANALYSIS')
    print('='*60)

    price = df['close'].values

    # Find swing points
    window = 12
    highs_idx = argrelextrema(price, np.greater_equal, order=window)[0]
    lows_idx = argrelextrema(price, np.less_equal, order=window)[0]

    # Create swing sequence
    swings = []
    for idx in highs_idx:
        swings.append({'idx': idx, 'type': 'H', 'price': price[idx], 'ts': df.index[idx]})
    for idx in lows_idx:
        swings.append({'idx': idx, 'type': 'L', 'price': price[idx], 'ts': df.index[idx]})
    swings.sort(key=lambda x: x['idx'])

    print(f'\nSwing Points: {len(swings)} ({len(highs_idx)} highs, {len(lows_idx)} lows)')

    # Detect5-wave impulse patterns
    impulse_patterns = []
    for i in range(len(swings)-4):
        s = swings[i:i+5]
        types = [p['type'] for p in s]

        # Impulse pattern: L-H-L-H-L (up) or H-L-H-L-H (down)
        if types == ['L', 'H', 'L', 'H', 'L']:
            # Check if each wave is higher (upward impulse)
            if s[1]['price'] > s[3]['price'] and s[3]['price'] > s[0]['price']:
                impulse_patterns.append({
                    'direction': 'UP',
                    'start': s[0]['ts'],
                    'end': s[4]['ts'],
                    'waves': s,
                })
        elif types == ['H', 'L', 'H', 'L', 'H']:
            # Check if each wave is lower (downward impulse)
            if s[1]['price'] < s[3]['price'] and s[3]['price'] < s[0]['price']:
                impulse_patterns.append({
                    'direction': 'DOWN',
                    'start': s[0]['ts'],
                    'end': s[4]['ts'],
                    'waves': s,
                })

    print(f'\nImpulse Patterns Found: {len(impulse_patterns)}')

    # Analyze wave relationships
    print(f'\nWave Relationships:')
    up_patterns = [p for p in impulse_patterns if p['direction'] == 'UP']
    down_patterns = [p for p in impulse_patterns if p['direction'] == 'DOWN']

    print(f'  Up impulses: {len(up_patterns)}')
    print(f'  Down impulses: {len(down_patterns)}')

    # Check Elliott Wave rules
    print(f'\nElliott Wave Rules Verification:')
    valid_count = 0
    for p in impulse_patterns[:100]:  # Check first100
        waves = p['waves']
        # Rule1: Wave2 cannot retrace more than100% of Wave1
        wave1_range = abs(waves[1]['price'] - waves[0]['price'])
        wave2_retrace = abs(waves[2]['price'] - waves[1]['price'])
        if wave2_retrace > wave1_range:
            continue

        # Rule3: Wave3 cannot be the shortest impulse wave
        wave3_range = abs(waves[3]['price'] - waves[2]['price'])
        wave1_range = abs(waves[1]['price'] - waves[0]['price'])
        wave5_range = abs(waves[4]['price'] - waves[3]['price'])
        if wave3_range < min(wave1_range, wave5_range):
            continue

        valid_count += 1

    print(f'  Valid patterns (Rule1+3): {valid_count}/100 checked')

    # Analyze wave proportions
    print(f'\nWave Proportion Analysis:')
    wave_ratios = []
    for p in impulse_patterns[:200]:
        waves = p['waves']
        wave1 = abs(waves[1]['price'] - waves[0]['price'])
        wave3 = abs(waves[3]['price'] - waves[2]['price'])
        wave5 = abs(waves[4]['price'] - waves[3]['price'])

        if wave1 > 0:
            wave_ratios.append({
                'w3_w1': wave3 / wave1,
                'w5_w1': wave5 / wave1,
                'w5_w3': wave5 / wave3 if wave3 > 0 else 0,
            })

    if wave_ratios:
        ratios_df = pd.DataFrame(wave_ratios)
        print(f'  Wave3/Wave1: mean={ratios_df["w3_w1"].mean():.2f}, median={ratios_df["w3_w1"].median():.2f}')
        print(f'  Wave5/Wave1: mean={ratios_df["w5_w1"].mean():.2f}, median={ratios_df["w5_w1"].median():.2f}')
        print(f'  Wave5/Wave3: mean={ratios_df["w5_w3"].mean():.2f}, median={ratios_df["w5_w3"].median():.2f}')

        # Check if ratios match Fibonacci
        PHI = 1.618033988749895
        print(f'\n  Fibonacci Comparison:')
        print(f'    Wave3/Wave1 near PHI (1.618): {(abs(ratios_df["w3_w1"] - PHI) < 0.3).mean()*100:.1f}%')
        print(f'    Wave5/Wave1 near1.0: {(abs(ratios_df["w5_w1"] -1.0) < 0.3).mean()*100:.1f}%')


def analyze_wave_timing(df):
    """Analyze timing of Elliott Waves."""
    print('\n' + '='*60)
    print('  WAVE TIMING ANALYSIS')
    print('='*60)

    price = df['close'].values
    window = 12
    highs_idx = argrelextrema(price, np.greater_equal, order=window)[0]
    lows_idx = argrelextrema(price, np.less_equal, order=window)[0]

    swings = []
    for idx in highs_idx:
        swings.append({'idx': idx, 'type': 'H', 'price': price[idx]})
    for idx in lows_idx:
        swings.append({'idx': idx, 'type': 'L', 'price': price[idx]})
    swings.sort(key=lambda x: x['idx'])

    # Analyze time between swings
    swing_times = [s['idx'] for s in swings]
    intervals = np.diff(swing_times)

    print(f'\nSwing Interval Statistics:')
    print(f'  Mean: {intervals.mean():.1f} hours ({intervals.mean()/24:.1f} days)')
    print(f'  Median: {np.median(intervals):.1f} hours ({np.median(intervals)/24:.1f} days)')
    print(f'  Std: {intervals.std():.1f} hours')
    print(f'  Min: {intervals.min():.1f} hours')
    print(f'  Max: {intervals.max():.1f} hours')

    # Check for Fibonacci time relationships
    FIB_NUMS = [3, 5, 8, 13, 21, 34, 55, 89]
    print(f'\nIntervals Matching Fibonacci Numbers (±20%):')
    for fib in FIB_NUMS:
        count = sum(1 for iv in intervals if abs(iv - fib*24) / (fib*24) < 0.2)
        pct = count / len(intervals) * 100
        print(f'  {fib:>3} days ({fib*24:>4}h): {count:>4} ({pct:>5.1f}%)')


def analyze_golden_spiral(df):
    """Analyze if price movements follow golden spiral proportions."""
    print('\n' + '='*60)
    print('  GOLDEN SPIRAL ANALYSIS')
    print('='*60)

    price = df['close'].values
    PHI = 1.618033988749895

    window = 24
    highs_idx = argrelextrema(price, np.greater_equal, order=window)[0]
    lows_idx = argrelextrema(price, np.less_equal, order=window)[0]

    # Analyze price ranges at different scales
    ranges = []
    for i in range(len(highs_idx)-1):
        high1 = price[highs_idx[i]]
        high2 = price[highs_idx[i+1]]
        low_between = price[highs_idx[i]:highs_idx[i+1]+1].min()
        range_size = high1 - low_between
        ranges.append(range_size)

    if len(ranges) > 10:
        print(f'\nPrice Range Analysis:')
        print(f'  Count: {len(ranges)}')
        print(f'  Mean: {np.mean(ranges):.2f}')
        print(f'  Std: {np.std(ranges):.2f}')

        # Check if ranges follow golden ratio
        sorted_ranges = sorted(ranges, reverse=True)
        print(f'\nTop10 Ranges:')
        for i, r in enumerate(sorted_ranges[:10]):
            if i > 0 and sorted_ranges[i-1] > 0:
                ratio = sorted_ranges[i-1] / r
                print(f'  {r:>12.2f}  ratio to prev: {ratio:.3f}')

        # Check consecutive range ratios
        print(f'\nConsecutive Range Ratios:')
        ratios = []
        for i in range(1, len(sorted_ranges)):
            if sorted_ranges[i] > 0:
                ratios.append(sorted_ranges[i-1] / sorted_ranges[i])

        if ratios:
            print(f'  Mean ratio: {np.mean(ratios):.3f}')
            print(f'  Near PHI (1.618): {(abs(np.array(ratios) - PHI) < 0.3).mean()*100:.1f}%')
            print(f'  Near PHI^2 (2.618): {(abs(np.array(ratios) - PHI**2) < 0.5).mean()*100:.1f}%')


if __name__ == '__main__':
    print('Loading BTC data...')
    df = load_btc('2022-01-01')
    print(f'Data: {len(df)} rows')

    analyze_fibonacci_retracement(df)
    analyze_fibonacci_extensions(df)
    analyze_fibonacci_time_zones(df)
    analyze_elliott_waves(df)
    analyze_wave_timing(df)
    analyze_golden_spiral(df)
