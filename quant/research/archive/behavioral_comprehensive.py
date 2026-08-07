"""
Behavioral Pattern Comprehensive Research
==========================================
Deep dive into all discovered patterns.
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


def load_btc(start='2022-01-01'):
    """Load BTC hourly data."""
    db = sqlite3.connect('D:/XNLH/data/clean_data.db')
    df = pd.read_sql(f'''
        SELECT ts, open, high, low, close, volume
        FROM ohlc_1h WHERE symbol="BTC-BINANCE" AND ts>="{start}" ORDER BY ts
    ''', db)
    db.close()
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    return df


def study_mean_reversion(df):
    """Deep study of mean reversion patterns."""
    df = df.copy()
    print('='*60)
    print('  MEAN REVERSION DEEP DIVE')
    print('='*60)

    # Test different thresholds and holding periods
    for lookback in [6, 12, 24, 48, 168]:
        df[f'ret_{lookback}h'] = df['close'].pct_change(lookback)

        print(f'\n--- {lookback}h lookback ---')
        print(f'  {"Drop":>8} {"Count":>8} {"Fwd 1h":>10} {"Fwd 4h":>10} {"Fwd 12h":>10} {"Fwd 24h":>10} {"Fwd 48h":>10}')
        print('  ' + '-'*65)

        for threshold in [-0.01, -0.02, -0.03, -0.05, -0.08]:
            subset = df[df[f'ret_{lookback}h'] < threshold]
            if len(subset) < 50:
                continue

            fwd_1h = subset['close'].pct_change(1).shift(-1).mean()
            fwd_4h = subset['close'].pct_change(4).shift(-4).mean()
            fwd_12h = subset['close'].pct_change(12).shift(-12).mean()
            fwd_24h = subset['close'].pct_change(24).shift(-24).mean()
            fwd_48h = subset['close'].pct_change(48).shift(-48).mean()

            print(f'  {threshold*100:>7.1f}% {len(subset):>8} {fwd_1h*100:>9.3f}% {fwd_4h*100:>9.3f}% {fwd_12h*100:>9.3f}% {fwd_24h*100:>9.3f}% {fwd_48h*100:>9.3f}%')

    # Statistical significance
    print(f'\n--- Statistical Tests ---')
    for lookback in [24, 48, 168]:
        ret_col = f'ret_{lookback}h'
        df[f'fwd_24h'] = df['close'].pct_change(24).shift(-24)

        drops = df[df[ret_col] < -0.03]['fwd_24h'].dropna()
        no_drops = df[df[ret_col] >= -0.03]['fwd_24h'].dropna()

        t_stat, p_val = stats.ttest_ind(drops, no_drops)
        print(f'  {lookback}h drop >3% vs rest: t={t_stat:.2f}, p={p_val:.4f}, n={len(drops)}')


def study_hourly_edge(df):
    """Study hourly trading edge."""
    df = df.copy()
    df['ret_1h'] = df['close'].pct_change(1)
    df['hour'] = df.index.hour

    print('\n' + '='*60)
    print('  HOURLY EDGE ANALYSIS')
    print('='*60)

    # Best hours for LONG vs SHORT
    hourly_stats = []
    for h in range(24):
        subset = df[df['hour'] == h]
        if len(subset) < 100:
            continue

        ret = subset['ret_1h']
        fwd_1h = subset['close'].pct_change(1).shift(-1)
        fwd_4h = subset['close'].pct_change(4).shift(-4)

        hourly_stats.append({
            'hour': h,
            'mean_ret': ret.mean(),
            'fwd_1h': fwd_1h.mean(),
            'fwd_4h': fwd_4h.mean(),
            'win_rate': (ret > 0).mean(),
            'count': len(subset),
        })

    stats_df = pd.DataFrame(hourly_stats)

    print(f'\nTop5 hours for LONG (highest fwd return):')
    top_long = stats_df.nlargest(5, 'fwd_1h')
    for _, r in top_long.iterrows():
        print(f'  {r["hour"]:>2}:00 UTC: fwd_1h={r["fwd_1h"]*100:+.4f}%, fwd_4h={r["fwd_4h"]*100:+.4f}%')

    print(f'\nTop5 hours for SHORT (lowest fwd return):')
    top_short = stats_df.nsmallest(5, 'fwd_1h')
    for _, r in top_short.iterrows():
        print(f'  {r["hour"]:>2}:00 UTC: fwd_1h={r["fwd_1h"]*100:+.4f}%, fwd_4h={r["fwd_4h"]*100:+.4f}%')

    # Test: buy at best hour, sell at worst hour
    print(f'\n--- Strategy: Buy at best hour, sell at worst hour ---')
    best_hour = stats_df.loc[stats_df['fwd_1h'].idxmax(), 'hour']
    worst_hour = stats_df.loc[stats_df['fwd_1h'].idxmin(), 'hour']
    print(f'  Buy at {best_hour}:00, sell at {worst_hour}:00')

    # Calculate returns for this strategy
    trades = []
    pos = None
    for i in range(len(df)):
        h = df.index[i].hour
        price = df['close'].iloc[i]

        if pos is None and h == best_hour:
            pos = {'entry': price, 'entry_idx': i}
        elif pos is not None and h == worst_hour:
            pnl = price / pos['entry'] - 1
            trades.append(pnl)
            pos = None

    if trades:
        print(f'  Trades: {len(trades)}')
        print(f'  Avg return: {np.mean(trades)*100:+.4f}%')
        print(f'  Win rate: {sum(1 for t in trades if t > 0)/len(trades)*100:.1f}%')
        print(f'  Total: {(1+np.mean(trades))**len(trades)*100:.2f}%')


def study_volatility_timing(df):
    """Study volatility-based timing."""
    df = df.copy()
    df['ret_1h'] = df['close'].pct_change(1)
    df['vol_24h'] = df['ret_1h'].rolling(24).std()
    df['vol_percentile'] = df['vol_24h'].rolling(168).rank(pct=True)

    print('\n' + '='*60)
    print('  VOLATILITY TIMING')
    print('='*60)

    # After low volatility, does volatility expand?
    print(f'\nVolatility expansion after low vol:')
    for pct in [0.1, 0.2, 0.3]:
        low_vol = df[df['vol_percentile'] < pct]
        if len(low_vol) < 100:
            continue

        fwd_vol_1h = low_vol['vol_24h'].shift(-1).mean()
        fwd_vol_4h = low_vol['vol_24h'].shift(-4).mean()
        fwd_vol_24h = low_vol['vol_24h'].shift(-24).mean()
        current_vol = low_vol['vol_24h'].mean()

        print(f'  <{pct*100:.0f}th percentile: current={current_vol*100:.4f}%, fwd_1h={fwd_vol_1h*100:.4f}%, fwd_24h={fwd_vol_24h*100:.4f}%')

    # Best times to trade (low vol = better risk/reward)
    print(f'\nExpected return by volatility regime:')
    for pct_range in [(0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.0)]:
        subset = df[(df['vol_percentile'] >= pct_range[0]) & (df['vol_percentile'] < pct_range[1])]
        if len(subset) < 100:
            continue

        fwd_24h = subset['close'].pct_change(24).shift(-24).mean()
        fwd_24h_std = subset['close'].pct_change(24).shift(-24).std()
        sharpe = fwd_24h / fwd_24h_std * np.sqrt(365) if fwd_24h_std > 0 else 0

        print(f'  {pct_range[0]*100:.0f}-{pct_range[1]*100:.0f}%: ret={fwd_24h*100:+.4f}%, sharpe={sharpe:.2f}')


def study_volume_price_divergence(df):
    """Study volume-price divergence patterns."""
    df = df.copy()
    df['ret_1h'] = df['close'].pct_change(1)
    df['vol_ma'] = df['volume'].rolling(24).mean()
    df['vol_ratio'] = df['volume'] / df['vol_ma']
    df['fwd_4h'] = df['close'].pct_change(4).shift(-4)
    df['fwd_24h'] = df['close'].pct_change(24).shift(-24)

    print('\n' + '='*60)
    print('  VOLUME-PRICE DIVERGENCE')
    print('='*60)

    # Price up + high volume
    print(f'\nPrice direction + Volume:')
    print(f'  {"Condition":>30} {"Count":>8} {"Fwd 4h":>10} {"Fwd 24h":>10}')
    print('  ' + '-'*65)

    conditions = [
        ('Price UP + High Vol', (df['ret_1h'] > 0.005) & (df['vol_ratio'] > 2)),
        ('Price UP + Low Vol', (df['ret_1h'] > 0.005) & (df['vol_ratio'] < 0.5)),
        ('Price DOWN + High Vol', (df['ret_1h'] < -0.005) & (df['vol_ratio'] > 2)),
        ('Price DOWN + Low Vol', (df['ret_1h'] < -0.005) & (df['vol_ratio'] < 0.5)),
        ('Price FLAT + High Vol', (df['ret_1h'].abs() < 0.002) & (df['vol_ratio'] > 2)),
        ('Price FLAT + Low Vol', (df['ret_1h'].abs() < 0.002) & (df['vol_ratio'] < 0.5)),
    ]

    for name, cond in conditions:
        subset = df[cond]
        if len(subset) < 50:
            continue
        print(f'  {name:>30} {len(subset):>8} {subset["fwd_4h"].mean()*100:>9.3f}% {subset["fwd_24h"].mean()*100:>9.3f}%')


def study_day_of_week_deep(df):
    """Deep study of day-of-week patterns."""
    df = df.copy()
    df['ret_1h'] = df['close'].pct_change(1)
    df['dow'] = df.index.dayofweek
    df['hour'] = df.index.hour

    print('\n' + '='*60)
    print('  DAY-OF-WEEK DEEP DIVE')
    print('='*60)

    days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

    # Best day + hour combinations
    print(f'\nBest Day+Hour combinations (top10):')
    combos = []
    for dow in range(7):
        for h in range(24):
            subset = df[(df['dow'] == dow) & (df['hour'] == h)]
            if len(subset) < 50:
                continue
            fwd_4h = subset['close'].pct_change(4).shift(-4).mean()
            combos.append({
                'dow': dow,
                'hour': h,
                'fwd_4h': fwd_4h,
                'count': len(subset),
            })

    combos_df = pd.DataFrame(combos)
    top10 = combos_df.nlargest(10, 'fwd_4h')
    for _, r in top10.iterrows():
        print(f'  {days[r["dow"]]} {r["hour"]:>2}:00 UTC: fwd_4h={r["fwd_4h"]*100:+.4f}%')

    print(f'\nWorst Day+Hour combinations (bottom10):')
    bottom10 = combos_df.nsmallest(10, 'fwd_4h')
    for _, r in bottom10.iterrows():
        print(f'  {days[r["dow"]]} {r["hour"]:>2}:00 UTC: fwd_4h={r["fwd_4h"]*100:+.4f}%')


def study_consecutive_patterns(df):
    """Study consecutive up/down patterns."""
    df = df.copy()
    df['ret_1h'] = df['close'].pct_change(1)
    df['direction'] = np.sign(df['ret_1h'])

    print('\n' + '='*60)
    print('  CONSECUTIVE PATTERNS')
    print('='*60)

    # Count consecutive moves
    streak = 0
    streaks = []
    for i in range(len(df)):
        if i == 0:
            streak = 1
        elif df['direction'].iloc[i] == df['direction'].iloc[i-1]:
            streak += 1
        else:
            streak = 1
        streaks.append(streak)

    df['streak'] = streaks
    df['fwd_1h'] = df['close'].pct_change(1).shift(-1)
    df['fwd_4h'] = df['close'].pct_change(4).shift(-4)

    print(f'\nAfter consecutive moves (same direction):')
    print(f'  {"Streak":>8} {"Count":>8} {"Fwd 1h":>10} {"Fwd 4h":>10} {"Direction":>10}')
    print('  ' + '-'*50)

    for streak_len in [2, 3, 4, 5, 6, 7, 8]:
        for direction in [1, -1]:
            subset = df[(df['streak'] >= streak_len) & (df['direction'] == direction)]
            if len(subset) < 50:
                continue

            # Only take the first occurrence of each streak
            first_of_streak = subset[subset['streak'] == streak_len]
            if len(first_of_streak) < 20:
                continue

            dir_name = 'UP' if direction == 1 else 'DOWN'
            print(f'  {streak_len:>8} {len(first_of_streak):>8} {first_of_streak["fwd_1h"].mean()*100:>9.3f}% {first_of_streak["fwd_4h"].mean()*100:>9.3f}% {dir_name:>10}')


def study_open_close_patterns(df):
    """Study patterns around daily open/close."""
    df = df.copy()
    df['ret_1h'] = df['close'].pct_change(1)
    df['hour'] = df.index.hour
    df['date'] = df.index.date

    print('\n' + '='*60)
    print('  DAILY OPEN/CLOSE PATTERNS')
    print('='*60)

    # First hour of day (00:00 UTC)
    first_hour = df[df['hour'] == 0]
    last_hour = df[df['hour'] == 23]

    print(f'\nFirst hour (00:00 UTC):')
    print(f'  Avg return: {first_hour["ret_1h"].mean()*100:+.4f}%')
    print(f'  Win rate: {(first_hour["ret_1h"] > 0).mean()*100:.1f}%')

    print(f'\nLast hour (23:00 UTC):')
    print(f'  Avg return: {last_hour["ret_1h"].mean()*100:+.4f}%')
    print(f'  Win rate: {(last_hour["ret_1h"] > 0).mean()*100:.1f}%')

    # Gap analysis (open vs previous close)
    df['prev_close'] = df['close'].shift(1)
    df['gap'] = df['open'] / df['prev_close'] - 1
    df['gap'] = df['gap'].replace([np.inf, -np.inf], np.nan)

    print(f'\nGap statistics:')
    print(f'  Mean gap: {df["gap"].mean()*100:+.4f}%')
    print(f'  Gap > 0.5%: {(df["gap"] > 0.005).mean()*100:.1f}%')
    print(f'  Gap < -0.5%: {(df["gap"] < -0.005).mean()*100:.1f}%')

    # After gap up/down
    gap_up = df[df['gap'] > 0.005]
    gap_down = df[df['gap'] < -0.005]

    if len(gap_up) > 50:
        print(f'\nAfter gap UP (>0.5%):')
        print(f'  Fwd 1h: {gap_up["ret_1h"].mean()*100:+.4f}%')
        print(f'  Fwd 4h: {df.loc[gap_up.index, "close"].pct_change(4).shift(-4).mean()*100:+.4f}%')

    if len(gap_down) > 50:
        print(f'\nAfter gap DOWN (<-0.5%):')
        print(f'  Fwd 1h: {gap_down["ret_1h"].mean()*100:+.4f}%')
        print(f'  Fwd 4h: {df.loc[gap_down.index, "close"].pct_change(4).shift(-4).mean()*100:+.4f}%')


if __name__ == '__main__':
    print('Loading BTC data...')
    df = load_btc('2022-01-01')
    print(f'Data: {len(df)} rows, {df.index[0]} to {df.index[-1]}')

    study_mean_reversion(df)
    study_hourly_edge(df)
    study_volatility_timing(df)
    study_volume_price_divergence(df)
    study_day_of_week_deep(df)
    study_consecutive_patterns(df)
    study_open_close_patterns(df)
