"""
Lunar Declination Backtest with Stop Loss
==========================================
Test strategy with5% stop loss.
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
    """Calculate lunar declination."""
    TROPICAL_MONTH =27.321661
    REF = datetime(2000,1,1,0,0)
    delta = dt - REF
    days = delta.total_seconds() /86400
    declination =28.5 * math.sin(2 * math.pi * days / TROPICAL_MONTH)
    return declination


def run_backtest(df, sl_pct=0.05, tp_pct=None, trail_pct=None):
    """Run backtest with optional SL/TP/Trail."""
    df = df.copy()
    df['lunar_decl'] = df.index.map(get_lunar_declination)

    trades = []
    pos = None
    fee = 0.0007

    for i in range(1, len(df)):
        price = df['close'].iloc[i]
        high = df['high'].iloc[i]
        low = df['low'].iloc[i]
        ts = df.index[i]
        decl = df['lunar_decl'].iloc[i]

        # Signal: long when north, short when south
        signal = 1 if decl > 0 else -1

        # Check exits first
        if pos is not None:
            side = pos['side']
            entry = pos['entry']
            exit_reason = None
            exit_price = None

            # Calculate PnL
            if side == 'long':
                pnl_pct = price / entry - 1
                # Update peak for trailing
                if high > pos.get('peak', entry):
                    pos['peak'] = high
                    if trail_pct:
                        pos['trail_stop'] = pos['peak'] * (1 - trail_pct)
            else:
                pnl_pct = 1 - price / entry
                if low < pos.get('peak', entry):
                    pos['peak'] = low
                    if trail_pct:
                        pos['trail_stop'] = pos['peak'] * (1 + trail_pct)

            # Check stop loss
            if sl_pct:
                if side == 'long' and low <= entry * (1 - sl_pct):
                    exit_reason = 'stop_loss'
                    exit_price = entry * (1 - sl_pct)
                elif side == 'short' and high >= entry * (1 + sl_pct):
                    exit_reason = 'stop_loss'
                    exit_price = entry * (1 + sl_pct)

            # Check take profit
            if tp_pct and not exit_reason:
                if side == 'long' and high >= entry * (1 + tp_pct):
                    exit_reason = 'take_profit'
                    exit_price = entry * (1 + tp_pct)
                elif side == 'short' and low <= entry * (1 - tp_pct):
                    exit_reason = 'take_profit'
                    exit_price = entry * (1 - tp_pct)

            # Check trailing stop
            if trail_pct and not exit_reason and 'trail_stop' in pos:
                if side == 'long' and low <= pos['trail_stop']:
                    exit_reason = 'trailing_sl'
                    exit_price = pos['trail_stop']
                elif side == 'short' and high >= pos['trail_stop']:
                    exit_reason = 'trailing_sl'
                    exit_price = pos['trail_stop']

            # Check signal change
            if not exit_reason:
                if (side == 'long' and signal != 1) or \
                   (side == 'short' and signal != -1):
                    exit_reason = 'signal_change'
                    exit_price = price

            # Execute exit
            if exit_reason:
                if exit_price is None:
                    exit_price = price
                pnl = exit_price / entry - 1 if side == 'long' else 1 - exit_price / entry
                pnl -= fee * 2
                trades.append({
                    'entry_time': pos['entry_time'],
                    'exit_time': ts,
                    'side': side,
                    'entry': entry,
                    'exit': exit_price,
                    'pnl': pnl,
                    'hold_hours': (ts - pos['entry_time']).total_seconds() / 3600,
                    'exit_reason': exit_reason,
                    'declination': decl,
                })
                pos = None

        # Open new position
        if pos is None:
            side = 'long' if signal == 1 else 'short'
            pos = {
                'side': side,
                'entry': price,
                'entry_time': ts,
                'peak': price,
            }

    # Close final position
    if pos is not None:
        price = df['close'].iloc[-1]
        ts = df.index[-1]
        side = pos['side']
        pnl = price / pos['entry'] - 1 if side == 'long' else 1 - price / pos['entry']
        pnl -= fee * 2
        trades.append({
            'entry_time': pos['entry_time'],
            'exit_time': ts,
            'side': side,
            'entry': pos['entry'],
            'exit': price,
            'pnl': pnl,
            'hold_hours': (ts - pos['entry_time']).total_seconds() / 3600,
            'exit_reason': 'end_of_data',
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
            print(f'  {side.upper()}: {len(side_trades)} trades, avg={side_trades["pnl"].mean()*100:+.4f}%')

    # Exit reasons
    print(f'\n  Exit Reasons:')
    for reason, count in trades['exit_reason'].value_counts().items():
        reason_trades = trades[trades['exit_reason'] == reason]
        print(f'    {reason}: {count} ({reason_trades["pnl"].mean()*100:+.4f}%)')

    # Monthly
    trades['month'] = pd.to_datetime(trades['entry_time']).dt.to_period('M')
    monthly = trades.groupby('month')['pnl'].apply(lambda x: (1+x).prod()-1)
    neg_months = (monthly < 0).sum()
    print(f'\n  Negative Months: {neg_months}/{len(monthly)}')

    return trades


if __name__ == '__main__':
    print('Loading BTC data...')
    df = load_btc('2022-01-01')
    print(f'Data: {len(df)} rows')

    # Test different SL levels
    print('\n' + '='*60)
    print('  TESTING DIFFERENT STOP LOSS LEVELS')
    print('='*60)

    for sl in [0.03, 0.05, 0.08, 0.10]:
        trades = run_backtest(df, sl_pct=sl)
        analyze(trades, f'SL={sl*100:.0f}%')

    # Best SL with TP
    print('\n' + '='*60)
    print('  TESTING SL + TP COMBINATIONS')
    print('='*60)

    for sl in [0.05, 0.08]:
        for tp in [0.10, 0.15, 0.20]:
            trades = run_backtest(df, sl_pct=sl, tp_pct=tp)
            analyze(trades, f'SL={sl*100:.0f}%, TP={tp*100:.0f}%')

    # Best combo with trailing
    print('\n' + '='*60)
    print('  TESTING SL + TP + TRAIL')
    print('='*60)

    trades = run_backtest(df, sl_pct=0.05, tp_pct=0.15, trail_pct=0.08)
    analyze(trades, 'SL=5%, TP=15%, Trail=8%')
