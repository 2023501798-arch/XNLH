"""
Behavioral Pattern Research
============================
Analyze time-of-day, day-of-week, and other behavioral patterns in crypto.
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


def load_btc_hourly(start='2022-01-01'):
    """Load BTC hourly data."""
    db = sqlite3.connect('D:/XNLH/data/clean_data.db')
    df = pd.read_sql(f'''
        SELECT ts, open, high, low, close, volume
        FROM ohlc_1h
        WHERE symbol="BTC-BINANCE" AND ts>="{start}"
        ORDER BY ts
    ''', db)
    db.close()
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    return df


def analyze_hour_of_day(df):
    """Analyze returns by hour of day (UTC)."""
    df = df.copy()
    df['ret_1h'] = df['close'].pct_change(1)
    df['ret_4h'] = df['close'].pct_change(4)
    df['ret_12h'] = df['close'].pct_change(12)
    df['hour'] = df.index.hour

    print('='*60)
    print('  Hour-of-Day Analysis (UTC)')
    print('='*60)

    # 1-hour returns by hour
    hourly = df.groupby('hour')['ret_1h'].agg(['mean', 'std', 'count'])
    hourly['sharpe'] = hourly['mean'] / hourly['std'] * np.sqrt(8760)
    hourly['win_rate'] = df.groupby('hour')['ret_1h'].apply(lambda x: (x > 0).mean())

    print(f'\n{"Hour":>6} {"Avg Ret":>10} {"Sharpe":>8} {"Win%":>8} {"Count":>8}')
    print('-'*45)
    for h in range(24):
        r = hourly.loc[h]
        print(f'{h:>6} {r["mean"]*100:>9.4f}% {r["sharpe"]:>7.2f} {r["win_rate"]*100:>7.1f}% {r["count"]:>8.0f}')

    # Best and worst hours
    best_hour = hourly['mean'].idxmax()
    worst_hour = hourly['mean'].idxmin()
    print(f'\nBest hour: {best_hour}:00 UTC ({hourly.loc[best_hour, "mean"]*100:+.4f}%)')
    print(f'Worst hour: {worst_hour}:00 UTC ({hourly.loc[worst_hour, "mean"]*100:+.4f}%)')

    # Statistical test: is the difference significant?
    best_returns = df[df['hour'] == best_hour]['ret_1h'].dropna()
    worst_returns = df[df['hour'] == worst_hour]['ret_1h'].dropna()
    t_stat, p_val = stats.ttest_ind(best_returns, worst_returns)
    print(f't-test (best vs worst): t={t_stat:.2f}, p={p_val:.4f}')

    return hourly


def analyze_day_of_week(df):
    """Analyze returns by day of week."""
    df = df.copy()
    df['ret_1h'] = df['close'].pct_change(1)
    df['ret_24h'] = df['close'].pct_change(24)
    df['dow'] = df.index.dayofweek  # 0=Mon, 6=Sun

    print('\n' + '='*60)
    print('  Day-of-Week Analysis')
    print('='*60)

    days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
    dow = df.groupby('dow')['ret_1h'].agg(['mean', 'std', 'count'])
    dow['sharpe'] = dow['mean'] / dow['std'] * np.sqrt(8760)
    dow['win_rate'] = df.groupby('dow')['ret_1h'].apply(lambda x: (x > 0).mean())

    print(f'\n{"Day":>6} {"Avg Ret":>10} {"Sharpe":>8} {"Win%":>8} {"Count":>8}')
    print('-'*45)
    for d in range(7):
        r = dow.loc[d]
        print(f'{days[d]:>6} {r["mean"]*100:>9.4f}% {r["sharpe"]:>7.2f} {r["win_rate"]*100:>7.1f}% {r["count"]:>8.0f}')

    # Weekend effect
    weekday_ret = df[df['dow'] < 5]['ret_1h'].mean()
    weekend_ret = df[df['dow'] >= 5]['ret_1h'].mean()
    print(f'\nWeekday avg: {weekday_ret*100:+.4f}%')
    print(f'Weekend avg: {weekend_ret*100:+.4f}%')
    print(f'Difference: {(weekend_ret - weekday_ret)*100:+.4f}%')


def analyze_session_returns(df):
    """Analyze returns by trading session (Asia/Europe/US)."""
    df = df.copy()
    df['ret_1h'] = df['close'].pct_change(1)
    df['hour'] = df.index.hour

    # Define sessions (UTC)
    # Asia: 00:00-08:00 (Tokyo, Shanghai)
    # Europe: 08:00-16:00 (London)
    # US: 16:00-24:00 (New York)
    def get_session(hour):
        if 0 <= hour < 8:
            return 'Asia'
        elif 8 <= hour < 16:
            return 'Europe'
        else:
            return 'US'

    df['session'] = df['hour'].apply(get_session)

    print('\n' + '='*60)
    print('  Trading Session Analysis')
    print('='*60)

    sessions = ['Asia', 'Europe', 'US']
    for session in sessions:
        s_data = df[df['session'] == session]['ret_1h'].dropna()
        mean_ret = s_data.mean()
        std_ret = s_data.std()
        sharpe = mean_ret / std_ret * np.sqrt(8760)
        win_rate = (s_data > 0).mean()
        print(f'\n{session} ({"00-08" if session=="Asia" else "08-16" if session=="Europe" else "16-24"} UTC):')
        print(f'  Avg Return: {mean_ret*100:+.4f}%')
        print(f'  Sharpe: {sharpe:.2f}')
        print(f'  Win Rate: {win_rate*100:.1f}%')
        print(f'  Samples: {len(s_data)}')


def analyze_fear_greed_patterns(df):
    """Analyze returns after large moves (proxy for fear/greed)."""
    df = df.copy()
    df['ret_1h'] = df['close'].pct_change(1)
    df['ret_24h'] = df['close'].pct_change(24)
    df['abs_ret_24h'] = df['ret_24h'].abs()

    print('\n' + '='*60)
    print('  Fear/Greed Pattern Analysis')
    print('='*60)

    # After large down moves (>3% in24h)
    large_down = df[df['ret_24h'] < -0.03]
    large_up = df[df['ret_24h'] > 0.03]

    print(f'\nAfter large DOWN moves (>3% in24h):')
    if len(large_down) > 0:
        fwd_1h = large_down['ret_1h'].shift(-1).dropna()
        fwd_4h = df.loc[large_down.index, 'close'].pct_change(4).shift(-4).dropna()
        fwd_12h = df.loc[large_down.index, 'close'].pct_change(12).shift(-12).dropna()
        print(f'  Next 1h: {fwd_1h.mean()*100:+.4f}% (n={len(fwd_1h)})')
        print(f'  Next 4h: {fwd_4h.mean()*100:+.4f}% (n={len(fwd_4h)})')
        print(f'  Next 12h: {fwd_12h.mean()*100:+.4f}% (n={len(fwd_12h)})')

    print(f'\nAfter large UP moves (>3% in24h):')
    if len(large_up) > 0:
        fwd_1h = large_up['ret_1h'].shift(-1).dropna()
        fwd_4h = df.loc[large_up.index, 'close'].pct_change(4).shift(-4).dropna()
        fwd_12h = df.loc[large_up.index, 'close'].pct_change(12).shift(-12).dropna()
        print(f'  Next 1h: {fwd_1h.mean()*100:+.4f}% (n={len(fwd_1h)})')
        print(f'  Next 4h: {fwd_4h.mean()*100:+.4f}% (n={len(fwd_4h)})')
        print(f'  Next 12h: {fwd_12h.mean()*100:+.4f}% (n={len(fwd_12h)})')

    # After 3 consecutive down hours
    df['down_streak'] = 0
    streak = 0
    for i in range(len(df)):
        if df['ret_1h'].iloc[i] < 0:
            streak += 1
        else:
            streak = 0
        df.iloc[i, df.columns.get_loc('down_streak')] = streak

    three_down = df[df['down_streak'] >= 3]
    print(f'\nAfter 3+ consecutive down hours:')
    if len(three_down) > 0:
        fwd_1h = three_down['ret_1h'].shift(-1).dropna()
        fwd_4h = df.loc[three_down.index, 'close'].pct_change(4).shift(-4).dropna()
        print(f'  Next 1h: {fwd_1h.mean()*100:+.4f}% (n={len(fwd_1h)})')
        print(f'  Next 4h: {fwd_4h.mean()*100:+.4f}% (n={len(fwd_4h)})')


def analyze_volume_patterns(df):
    """Analyze volume and price relationship."""
    df = df.copy()
    df['ret_1h'] = df['close'].pct_change(1)
    df['vol_ma'] = df['volume'].rolling(24).mean()
    df['vol_ratio'] = df['volume'] / df['vol_ma']

    print('\n' + '='*60)
    print('  Volume Pattern Analysis')
    print('='*60)

    # High volume vs low volume
    high_vol = df[df['vol_ratio'] > 2.0]
    low_vol = df[df['vol_ratio'] < 0.5]

    print(f'\nHigh volume (>2x average):')
    print(f'  Count: {len(high_vol)}')
    print(f'  Avg return: {high_vol["ret_1h"].mean()*100:+.4f}%')
    print(f'  Win rate: {(high_vol["ret_1h"] > 0).mean()*100:.1f}%')

    print(f'\nLow volume (<0.5x average):')
    print(f'  Count: {len(low_vol)}')
    print(f'  Avg return: {low_vol["ret_1h"].mean()*100:+.4f}%')
    print(f'  Win rate: {(low_vol["ret_1h"] > 0).mean()*100:.1f}%')


if __name__ == '__main__':
    print('Loading BTC data...')
    df = load_btc_hourly('2022-01-01')
    print(f'Data: {len(df)} rows, {df.index[0]} to {df.index[-1]}')

    # Run all analyses
    hourly_stats = analyze_hour_of_day(df)
    analyze_day_of_week(df)
    analyze_session_returns(df)
    analyze_fear_greed_patterns(df)
    analyze_volume_patterns(df)
