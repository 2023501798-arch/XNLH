"""
Time-Based Trading Strategy Research
=====================================
Analyze hourly trading edges in detail.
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


def load_data(start='2022-01-01'):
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


def analyze_hourly_returns(df):
    """Detailed hourly return analysis."""
    df = df.copy()
    df['ret_1h'] = df['close'].pct_change(1)
    df['hour'] = df.index.hour
    df['dow'] = df.index.dayofweek

    print('='*60)
    print('  HOURLY RETURN ANALYSIS')
    print('='*60)

    # Calculate hourly stats
    hourly = []
    for h in range(24):
        subset = df[df['hour'] == h]
        ret = subset['ret_1h'].dropna()
        if len(ret) < 100:
            continue

        # Forward returns
        fwd_1h = subset['close'].pct_change(1).shift(-1).dropna()
        fwd_4h = subset['close'].pct_change(4).shift(-4).dropna()

        hourly.append({
            'hour': h,
            'mean_ret': ret.mean(),
            'std_ret': ret.std(),
            'win_rate': (ret > 0).mean(),
            'fwd_1h': fwd_1h.mean(),
            'fwd_4h': fwd_4h.mean(),
            'count': len(ret),
        })

    hourly_df = pd.DataFrame(hourly)

    # Sort by forward return
    print(f'\nRanked by 1h forward return:')
    print(f'  {"Hour":>6} {"Fwd 1h":>10} {"Fwd 4h":>10} {"Win%":>8} {"Sharpe":>8}')
    print('  ' + '-'*45)

    for _, r in hourly_df.sort_values('fwd_1h', ascending=False).iterrows():
        sharpe = r['fwd_1h'] / r['std_ret'] * np.sqrt(8760) if r['std_ret'] > 0 else 0
        print(f'  {r["hour"]:>6} {r["fwd_1h"]*100:>9.4f}% {r["fwd_4h"]*100:>9.4f}% {r["win_rate"]*100:>7.1f}% {sharpe:>7.2f}')

    return hourly_df


def test_time_strategy(df, entry_hour, exit_hour, label=''):
    """Test a specific time-based strategy."""
    df = df.copy()
    df['hour'] = df.index.hour

    trades = []
    pos = None

    for i in range(len(df)):
        h = df.index[i].hour
        price = df['close'].iloc[i]
        ts = df.index[i]

        if pos is None and h == entry_hour:
            pos = {'entry': price, 'entry_time': ts}
        elif pos is not None and h == exit_hour:
            pnl = price / pos['entry'] - 1
            trades.append({
                'entry_time': pos['entry_time'],
                'exit_time': ts,
                'entry_price': pos['entry'],
                'exit_price': price,
                'pnl': pnl,
                'hold_hours': (ts - pos['entry_time']).total_seconds() / 3600,
            })
            pos = None

    if not trades:
        print(f'{label}: No trades')
        return None

    trades_df = pd.DataFrame(trades)
    ret = trades_df['pnl']

    total_ret = (1 + ret).prod() - 1
    sharpe = ret.mean() / ret.std() * np.sqrt(len(ret) / ((trades_df['exit_time'].max() - trades_df['exit_time'].min()).days / 365)) if ret.std() > 0 else 0
    wr = (ret > 0).mean()
    mdd = ((1 + ret).cumprod() / (1 + ret).cumprod().cummax() - 1).min()

    print(f'\n{"="*50}')
    print(f'  {label}')
    print(f'{"="*50}')
    print(f'  Entry: {entry_hour}:00 UTC')
    print(f'  Exit: {exit_hour}:00 UTC')
    print(f'  Trades: {len(trades_df)}')
    print(f'  Win Rate: {wr*100:.1f}%')
    print(f'  Avg Return: {ret.mean()*100:+.4f}%')
    print(f'  Total Return: {total_ret*100:+.2f}%')
    print(f'  Sharpe: {sharpe:.2f}')
    print(f'  Max DD: {mdd*100:.2f}%')
    print(f'  Avg Hold: {trades_df["hold_hours"].mean():.1f}h')

    # Monthly breakdown
    trades_df['month'] = pd.to_datetime(trades_df['entry_time']).dt.to_period('M')
    monthly = trades_df.groupby('month')['pnl'].apply(lambda x: (1+x).prod()-1)
    neg_months = (monthly < 0).sum()
    print(f'  Negative Months: {neg_months}/{len(monthly)}')

    return trades_df


def find_best_combinations(df):
    """Find best entry/exit hour combinations."""
    df = df.copy()
    df['hour'] = df.index.hour

    print('\n' + '='*60)
    print('  BEST ENTRY/EXIT COMBINATIONS')
    print('='*60)

    results = []
    for entry_h in range(24):
        for exit_h in range(24):
            if entry_h == exit_h:
                continue

            trades = []
            pos = None
            for i in range(len(df)):
                h = df.index[i].hour
                price = df['close'].iloc[i]

                if pos is None and h == entry_h:
                    pos = price
                elif pos is not None and h == exit_h:
                    pnl = price / pos - 1
                    trades.append(pnl)
                    pos = None

            if len(trades) < 100:
                continue

            avg_ret = np.mean(trades)
            wr = sum(1 for t in trades if t > 0) / len(trades)

            results.append({
                'entry': entry_h,
                'exit': exit_h,
                'avg_ret': avg_ret,
                'win_rate': wr,
                'trades': len(trades),
            })

    results_df = pd.DataFrame(results)

    # Top10 by average return
    print(f'\nTop10 by average return:')
    print(f'  {"Entry":>6} {"Exit":>6} {"Avg Ret":>10} {"Win%":>8} {"Trades":>8}')
    print('  ' + '-'*40)

    for _, r in results_df.nlargest(10, 'avg_ret').iterrows():
        print(f'  {r["entry"]:>6} {r["exit"]:>6} {r["avg_ret"]*100:>9.4f}% {r["win_rate"]*100:>7.1f}% {r["trades"]:>8}')

    # Top10 by win rate
    print(f'\nTop10 by win rate:')
    print(f'  {"Entry":>6} {"Exit":>6} {"Avg Ret":>10} {"Win%":>8} {"Trades":>8}')
    print('  ' + '-'*40)

    for _, r in results_df.nlargest(10, 'win_rate').iterrows():
        print(f'  {r["entry"]:>6} {r["exit"]:>6} {r["avg_ret"]*100:>9.4f}% {r["win_rate"]*100:>7.1f}% {r["trades"]:>8}')


def analyze_by_day_of_week(df, entry_hour, exit_hour):
    """Analyze strategy performance by day of week."""
    df = df.copy()
    df['hour'] = df.index.hour
    df['dow'] = df.index.dayofweek
    days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

    print('\n' + '='*60)
    print(f'  STRATEGY BY DAY OF WEEK')
    print(f'  Entry: {entry_hour}:00, Exit: {exit_hour}:00')
    print('='*60)

    for dow in range(7):
        trades = []
        pos = None
        for i in range(len(df)):
            if df.index[i].dayofweek != dow:
                continue
            h = df.index[i].hour
            price = df['close'].iloc[i]

            if pos is None and h == entry_hour:
                pos = price
            elif pos is not None and h == exit_hour:
                pnl = price / pos - 1
                trades.append(pnl)
                pos = None

        if len(trades) < 50:
            continue

        avg_ret = np.mean(trades)
        wr = sum(1 for t in trades if t > 0) / len(trades)
        print(f'  {days[dow]:>4}: avg={avg_ret*100:+.4f}%, win={wr*100:.1f}%, n={len(trades)}')


def analyze_by_month(df, entry_hour, exit_hour):
    """Analyze strategy performance by month."""
    df = df.copy()
    df['hour'] = df.index.hour
    df['month'] = df.index.month

    print('\n' + '='*60)
    print(f'  STRATEGY BY MONTH')
    print(f'  Entry: {entry_hour}:00, Exit: {exit_hour}:00')
    print('='*60)

    months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    for m in range(1, 13):
        trades = []
        pos = None
        for i in range(len(df)):
            if df.index[i].month != m:
                continue
            h = df.index[i].hour
            price = df['close'].iloc[i]

            if pos is None and h == entry_hour:
                pos = price
            elif pos is not None and h == exit_hour:
                pnl = price / pos - 1
                trades.append(pnl)
                pos = None

        if len(trades) < 50:
            continue

        avg_ret = np.mean(trades)
        wr = sum(1 for t in trades if t > 0) / len(trades)
        print(f'  {months[m-1]:>4}: avg={avg_ret*100:+.4f}%, win={wr*100:.1f}%, n={len(trades)}')


if __name__ == '__main__':
    print('Loading BTC data...')
    df = load_data('2022-01-01')
    print(f'Data: {len(df)} rows')

    # Detailed hourly analysis
    hourly_df = analyze_hourly_returns(df)

    # Find best combinations
    find_best_combinations(df)

    # Test specific strategies
    test_time_strategy(df, 4, 0, 'Strategy: Buy 4:00, Sell 0:00')
    test_time_strategy(df, 4, 20, 'Strategy: Buy 4:00, Sell 20:00')
    test_time_strategy(df, 3, 23, 'Strategy: Buy 3:00, Sell 23:00')

    # Analyze by day of week
    analyze_by_day_of_week(df, 4, 0)

    # Analyze by month
    analyze_by_month(df, 4, 0)
