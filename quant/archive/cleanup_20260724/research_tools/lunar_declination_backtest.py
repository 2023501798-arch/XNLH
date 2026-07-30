"""
Lunar Declination Backtest
===========================
Test strategy: Only go LONG when Moon is in northern hemisphere.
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


def get_lunar_declination(dt):
    """Calculate lunar declination (north/south of equator)."""
    TROPICAL_MONTH =27.321661
    REF = datetime(2000,1,1,0,0)
    delta = dt - REF
    days = delta.total_seconds() /86400
    declination =28.5 * math.sin(2 * math.pi * days / TROPICAL_MONTH)
    return declination


def run_backtest(df, mode='long_only_north'):
    """Run backtest based on lunar declination."""
    df = df.copy()
    df['lunar_decl'] = df.index.map(get_lunar_declination)
    df['ret_1h'] = df['close'].pct_change(1)

    trades = []
    pos = None
    fee = 0.0007

    for i in range(1, len(df)):
        price = df['close'].iloc[i]
        ts = df.index[i]
        decl = df['lunar_decl'].iloc[i]

        # Determine signal based on mode
        if mode == 'long_only_north':
            # Long when moon is north, flat when south
            signal = 1 if decl > 0 else 0
        elif mode == 'long_north_short_south':
            # Long when north, short when south
            signal = 1 if decl > 0 else -1
        elif mode == 'threshold':
            # Long when declination > 15°, short when < -15°
            if decl > 15:
                signal = 1
            elif decl < -15:
                signal = -1
            else:
                signal = 0
        else:
            signal = 0

        # Close position if signal changes
        if pos is not None:
            if (pos['side'] == 'long' and signal != 1) or \
               (pos['side'] == 'short' and signal != -1):
                pnl = price / pos['entry'] - 1 if pos['side'] == 'long' else 1 - price / pos['entry']
                pnl -= fee * 2
                trades.append({
                    'entry_time': pos['entry_time'],
                    'exit_time': ts,
                    'side': pos['side'],
                    'entry': pos['entry'],
                    'exit': price,
                    'pnl': pnl,
                    'hold_hours': (ts - pos['entry_time']).total_seconds() / 3600,
                    'declination': decl,
                })
                pos = None

        # Open new position
        if pos is None and signal != 0:
            side = 'long' if signal == 1 else 'short'
            pos = {
                'side': side,
                'entry': price,
                'entry_time': ts,
            }

    # Close final position
    if pos is not None:
        price = df['close'].iloc[-1]
        ts = df.index[-1]
        pnl = price / pos['entry'] - 1 if pos['side'] == 'long' else 1 - price / pos['entry']
        pnl -= fee * 2
        trades.append({
            'entry_time': pos['entry_time'],
            'exit_time': ts,
            'side': pos['side'],
            'entry': pos['entry'],
            'exit': price,
            'pnl': pnl,
            'hold_hours': (ts - pos['entry_time']).total_seconds() / 3600,
            'declination':0,
        })

    return pd.DataFrame(trades)


def analyze(trades, label=''):
    """Analyze backtest results."""
    if len(trades) == 0:
        print(f'{label}: No trades')
        return

    ret = trades['pnl']
    total_ret = (1 + ret).prod() - 1
    wr = (ret > 0).mean()
    sharpe = ret.mean() / ret.std() * np.sqrt(len(ret) / ((trades['exit_time'].max() - trades['exit_time'].min()).days / 365)) if ret.std() > 0 else 0
    mdd = ((1 + ret).cumprod() / (1 + ret).cumprod().cummax() - 1).min()

    # Exposure
    total_hours = (trades['exit_time'].max() - trades['exit_time'].min()).total_seconds() / 3600
    in_trade_hours = trades['hold_hours'].sum()
    exposure = in_trade_hours / total_hours if total_hours > 0 else 0

    print(f'\n{"="*50}')
    print(f'  {label}')
    print(f'{"="*50}')
    print(f'  Trades: {len(trades)}')
    print(f'  Win Rate: {wr*100:.1f}%')
    print(f'  Avg Return: {ret.mean()*100:+.4f}%')
    print(f'  Total Return: {total_ret*100:+.2f}%')
    print(f'  Sharpe: {sharpe:.2f}')
    print(f'  Max DD: {mdd*100:.2f}%')
    print(f'  Exposure: {exposure*100:.1f}%')
    print(f'  Avg Hold: {trades["hold_hours"].mean():.1f}h')

    # By side
    for side in ['long', 'short']:
        side_trades = trades[trades['side'] == side]
        if len(side_trades) > 0:
            print(f'\n  {side.upper()}: {len(side_trades)} trades, avg={side_trades["pnl"].mean()*100:+.4f}%')

    # Monthly
    trades['month'] = pd.to_datetime(trades['entry_time']).dt.to_period('M')
    monthly = trades.groupby('month')['pnl'].apply(lambda x: (1+x).prod()-1)
    neg_months = (monthly < 0).sum()
    print(f'\n  Negative Months: {neg_months}/{len(monthly)}')

    return trades


def compare_with_buy_hold(df):
    """Compare with buy and hold."""
    df = df.copy()
    df['lunar_decl'] = df.index.map(get_lunar_declination)

    # Buy and hold
    buy_hold_ret = df['close'].iloc[-1] / df['close'].iloc[0] - 1

    # Only hold when moon is north
    north_hours = (df['lunar_decl'] > 0).sum()
    total_hours = len(df)
    north_pct = north_hours / total_hours

    print(f'\n{"="*50}')
    print(f'  COMPARISON')
    print(f'{"="*50}')
    print(f'  Buy & Hold: {buy_hold_ret*100:+.2f}%')
    print(f'  Moon North time: {north_pct*100:.1f}%')


if __name__ == '__main__':
    print('Loading BTC data...')
    df = load_btc('2022-01-01')
    print(f'Data: {len(df)} rows')

    # Strategy1: Long only when moon is north
    trades1 = run_backtest(df, 'long_only_north')
    analyze(trades1, 'LONG when Moon North, FLAT when South')

    # Strategy2: Long north, short south
    trades2 = run_backtest(df, 'long_north_short_south')
    analyze(trades2, 'LONG when North, SHORT when South')

    # Strategy3: Threshold (strong declination only)
    trades3 = run_backtest(df, 'threshold')
    analyze(trades3, 'LONG when >15°, SHORT when <-15°')

    # Compare
    compare_with_buy_hold(df)
