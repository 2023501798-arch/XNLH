"""
3-Coin Backtest: BTC + HYPE + ZEC
=================================
From when all three have data (2025-05-30) to latest.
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


def load_data(start='2025-05-30'):
    """Load OI and price data for all three coins."""
    db_oi = sqlite3.connect('D:/XNLH/data/binance_metrics.db')
    db_p = sqlite3.connect('D:/XNLH/data/clean_data.db')

    oi_map = {'BTC': 'BTCUSDT', 'HYPE': 'HYPEUSDT', 'ZEC': 'ZECUSDT'}
    price_map = {'BTC': 'BTC-BINANCE', 'HYPE': 'HYPE-BINANCE', 'ZEC': 'ZEC-BINANCE'}

    data = {}
    for coin in ['BTC', 'HYPE', 'ZEC']:
        # OI (5min -> hourly)
        oi = pd.read_sql(f'SELECT ts, oi_value FROM metrics_5m WHERE symbol="{oi_map[coin]}" AND ts>="{start}" ORDER BY ts', db_oi)
        oi['ts'] = pd.to_datetime(oi['ts'])
        oi.set_index('ts', inplace=True)
        oi_h = oi.resample('1h').last().dropna()

        # Price (1H)
        p = pd.read_sql(f'SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol="{price_map[coin]}" AND ts>="{start}" ORDER BY ts', db_p)
        p['ts'] = pd.to_datetime(p['ts'])
        p.set_index('ts', inplace=True)

        merged = oi_h.join(p, how='inner').dropna()
        merged['factor'] = merged['oi_value'].pct_change(24)
        merged = merged.dropna(subset=['factor'])
        data[coin] = merged

    db_oi.close()
    db_p.close()
    return data


def build_signal(df, lookback=168, threshold=20):
    """Build pulse signal."""
    n = len(df)
    sig = np.zeros(n)
    for i in range(lookback, n):
        window = df['factor'].iloc[max(0, i-lookback):i].dropna()
        if len(window) < 30:
            continue
        val = df['factor'].iloc[i]
        if not np.isfinite(val):
            continue
        p_high = np.percentile(window, 100 - threshold)
        p_low = np.percentile(window, threshold)
        if val >= p_high:
            sig[i] = 1
        elif val <= p_low:
            sig[i] = -1
    df['signal'] = sig
    return df


def run_backtest(df, symbol, sl=0.05, tp=0.05, trail=0.04, max_hold=24, fee=0.0007):
    """Run backtest for single symbol."""
    n = len(df)
    trades = []
    pos = None

    for i in range(1, n):
        price = df['close'].iloc[i]
        high = df['high'].iloc[i]
        low = df['low'].iloc[i]
        signal = df['signal'].iloc[i]
        ts = df.index[i]

        if pos is not None:
            side = pos['side']
            entry = pos['entry']
            hold = i - pos['entry_idx']

            if side == 'long':
                pnl_pct = price / entry - 1
                pos['peak'] = max(pos['peak'], high)
                trail_pct = 1 - low / pos['peak']
            else:
                pnl_pct = 1 - price / entry
                pos['peak'] = min(pos['peak'], low)
                trail_pct = high / pos['peak'] - 1

            exit_reason = None
            if pnl_pct >= tp:
                exit_reason = 'take_profit'
            elif pnl_pct <= -sl:
                exit_reason = 'stop_loss'
            elif trail_pct > trail and pnl_pct > 0:
                exit_reason = 'trailing_sl'
            elif hold >= max_hold:
                exit_reason = 'timeout'
            elif signal == 0:
                exit_reason = 'signal_exit'
            elif (side == 'long' and signal == -1) or (side == 'short' and signal == 1):
                exit_reason = 'reversal'

            if exit_reason:
                trades.append({
                    'symbol': symbol,
                    'entry_time': pos['entry_time'],
                    'exit_time': ts,
                    'side': side,
                    'entry_price': entry,
                    'exit_price': price,
                    'pnl_pct': pnl_pct - fee * 2,
                    'hold_hours': hold,
                    'exit_reason': exit_reason,
                })
                pos = None

        if pos is None and signal != 0:
            side = 'long' if signal == 1 else 'short'
            pos = {
                'side': side,
                'entry': price,
                'entry_idx': i,
                'entry_time': ts,
                'peak': price,
            }

    return pd.DataFrame(trades)


def analyze(trades, label=''):
    """Analyze results."""
    if len(trades) == 0:
        print(f'{label}: No trades')
        return

    ret = trades['pnl_pct']
    total_ret = (1 + ret).prod() - 1
    wr = (ret > 0).mean()
    mdd = ((1 + ret).cumprod() / (1 + ret).cumprod().cummax() - 1).min()
    avg_win = ret[ret > 0].mean() if len(ret[ret > 0]) > 0 else 0
    avg_loss = ret[ret <= 0].mean() if len(ret[ret <= 0]) > 0 else 0
    pf = abs(ret[ret > 0].sum() / ret[ret <= 0].sum()) if len(ret[ret <= 0]) > 0 and ret[ret <= 0].sum() != 0 else float('inf')

    print(f'\n{"="*60}')
    print(f'  {label}')
    print(f'{"="*60}')
    print(f'  Trades: {len(trades)}')
    print(f'  Win Rate: {wr*100:.1f}%')
    print(f'  Total Return: {total_ret*100:+.2f}%')
    print(f'  Max DD: {mdd*100:.2f}%')
    print(f'  Avg Win: {avg_win*100:+.2f}%')
    print(f'  Avg Loss: {avg_loss*100:+.2f}%')
    print(f'  Profit Factor: {pf:.2f}')

    # Exit reasons
    print(f'\n  Exit Reasons:')
    for reason, count in trades['exit_reason'].value_counts().items():
        r = trades[trades['exit_reason'] == reason]['pnl_pct']
        print(f'    {reason}: {count} ({r.mean()*100:+.2f}%)')

    # By side
    for side in ['long', 'short']:
        s = trades[trades['side'] == side]
        if len(s) > 0:
            print(f'\n  {side.upper()}: {len(s)} trades, avg={s["pnl_pct"].mean()*100:+.2f}%')

    # Monthly
    trades['month'] = pd.to_datetime(trades['entry_time']).dt.to_period('M')
    monthly = trades.groupby('month')['pnl_pct'].apply(lambda x: (1+x).prod()-1)
    print(f'\n  Monthly:')
    for m, r in monthly.items():
        print(f'    {m}: {r*100:+.2f}%')

    return trades


if __name__ == '__main__':
    print('Loading data...')
    data = load_data('2025-05-30')

    all_trades = []
    for coin in ['BTC', 'HYPE', 'ZEC']:
        df = data[coin]
        print(f'\n{coin}: {len(df)} rows, {df.index[0]} to {df.index[-1]}')
        df = build_signal(df, lookback=168, threshold=20)
        trades = run_backtest(df, coin, sl=0.05, tp=0.05, trail=0.04, max_hold=24, fee=0.0007)
        all_trades.append(trades)
        analyze(trades, f'{coin} (2025-05-30 to 2026-07-13)')

    # Combined
    combined = pd.concat(all_trades, ignore_index=True)
    combined = combined.sort_values('entry_time')
    analyze(combined, 'Combined: BTC + HYPE + ZEC')

    # Export to CSV
    combined.to_csv('D:/XNLH/quant/backtest/backtest_3coins_trades.csv', index=False)
    print(f'\nTrades exported to backtest_3coins_trades.csv')
