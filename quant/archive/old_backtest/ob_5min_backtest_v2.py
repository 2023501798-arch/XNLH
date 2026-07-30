"""
5-Minute vs Hourly OI Backtest (Corrected)
==========================================
Compare5min signals vs hourly signals with proper price alignment.
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3
import pandas as pd
import numpy as np


def load_5min_data(symbol='BTCUSDT', start='2024-01-01'):
    """Load5min OI and price data."""
    # OI (5min)
    db = sqlite3.connect('D:/XNLH/data/binance_metrics.db')
    oi = pd.read_sql(f'''
        SELECT ts, oi_value FROM metrics_5m
        WHERE symbol="{symbol}" AND ts>="{start}" ORDER BY ts
    ''', db)
    db.close()

    # Price (1H) - resample to5min
    db = sqlite3.connect('D:/XNLH/data/clean_data.db')
    price_map = {'BTCUSDT': 'BTC-BINANCE', 'HYPEUSDT': 'HYPE-BINANCE', 'ZECUSDT': 'ZEC-BINANCE'}
    price = pd.read_sql(f'''
        SELECT ts, open, high, low, close FROM ohlc_1h
        WHERE symbol="{price_map[symbol]}" AND ts>="{start}" ORDER BY ts
    ''', db)
    db.close()

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts').sort_index()
    oi = oi[~oi.index.duplicated(keep='last')]

    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts').sort_index()
    price_5m = price.resample('5min').ffill()

    merged = oi.join(price_5m, how='inner').dropna()
    return merged


def load_hourly_data(symbol='BTCUSDT', start='2024-01-01'):
    """Load hourly OI and price data."""
    # OI (5min -> hourly)
    db = sqlite3.connect('D:/XNLH/data/binance_metrics.db')
    oi = pd.read_sql(f'''
        SELECT ts, oi_value FROM metrics_5m
        WHERE symbol="{symbol}" AND ts>="{start}" ORDER BY ts
    ''', db)
    db.close()

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts').sort_index()
    oi_hourly = oi.resample('1h').last().dropna()

    # Price (1H)
    db = sqlite3.connect('D:/XNLH/data/clean_data.db')
    price_map = {'BTCUSDT': 'BTC-BINANCE', 'HYPEUSDT': 'HYPE-BINANCE', 'ZECUSDT': 'ZEC-BINANCE'}
    price = pd.read_sql(f'''
        SELECT ts, open, high, low, close FROM ohlc_1h
        WHERE symbol="{price_map[symbol]}" AND ts>="{start}" ORDER BY ts
    ''', db)
    db.close()

    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts').sort_index()

    merged = oi_hourly.join(price, how='inner').dropna()
    return merged


def calc_factor(df, lookback):
    """Calculate oi_val_chg_24h."""
    df = df.copy()
    df['oi_chg'] = df['oi_value'].pct_change(lookback)
    df = df.replace([np.inf, -np.inf], np.nan)
    df = df.dropna(subset=['oi_chg'])
    return df


def build_signal(df, lookback, threshold=20):
    """Build pulse signal."""
    df = df.copy()
    n = len(df)
    sig = np.zeros(n)

    for i in range(lookback, n):
        window = df['oi_chg'].iloc[max(0, i-lookback):i].dropna()
        if len(window) < 30:
            continue
        val = df['oi_chg'].iloc[i]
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


def run_backtest(df, tp=0.05, sl=0.05, trail=0.04, max_hold=24, fee=0.0007):
    """Run backtest."""
    n = len(df)
    trades = []
    pos = None

    for i in range(1, n):
        price = df['close'].iloc[i]
        signal = df['signal'].iloc[i]
        ts = df.index[i]

        if pos is not None:
            side = pos['side']
            entry = pos['entry']
            hold = i - pos['entry_idx']

            if side == 'long':
                pnl_pct = price / entry - 1
                pos['peak'] = max(pos['peak'], price)
                trail_pct = 1 - price / pos['peak']
            else:
                pnl_pct = 1 - price / entry
                pos['peak'] = min(pos['peak'], price)
                trail_pct = price / pos['peak'] - 1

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
                    'entry_time': pos['entry_time'],
                    'exit_time': ts,
                    'side': side,
                    'entry_price': entry,
                    'exit_price': price,
                    'pnl_pct': pnl_pct - fee * 2,
                    'hold_bars': hold,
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
    wins = ret[ret > 0]
    losses = ret[ret <= 0]

    total_ret = (1 + ret).prod() - 1
    sharpe = ret.mean() / ret.std() * np.sqrt(365 * 24) if ret.std() > 0 else 0
    wr = len(wins) / len(trades) * 100
    pf = wins.sum() / abs(losses.sum()) if len(losses) > 0 and losses.sum() != 0 else float('inf')

    cum = (1 + ret).cumprod()
    dd = cum / cum.cummax() - 1
    mdd = dd.min()

    print(f'\n{"="*50}')
    print(f'  {label}')
    print(f'{"="*50}')
    print(f'  Trades: {len(trades)}')
    print(f'  Win Rate: {wr:.1f}%')
    print(f'  Total Return: {total_ret*100:+.2f}%')
    print(f'  Sharpe: {sharpe:.2f}')
    print(f'  Max DD: {mdd*100:.2f}%')
    print(f'  Profit Factor: {pf:.2f}')

    if 'hold_bars' in trades.columns:
        avg_hold = trades['hold_bars'].mean()
        print(f'  Avg Hold: {avg_hold:.0f} bars')

    print(f'\n  Exit Reasons:')
    for reason, count in trades['exit_reason'].value_counts().items():
        print(f'    {reason}: {count}')

    trades['month'] = pd.to_datetime(trades['entry_time']).dt.to_period('M')
    monthly = trades.groupby('month')['pnl_pct'].apply(lambda x: (1+x).prod()-1)
    print(f'\n  Monthly:')
    for m, r in monthly.items():
        print(f'    {m}: {r*100:+.2f}%')


if __name__ == '__main__':
    print('=== BTC Backtest:5min vs Hourly ===\n')

    #5min backtest
    print('Loading5min data...')
    df_5m = load_5min_data('BTCUSDT', '2024-01-01')
    df_5m = calc_factor(df_5m, lookback=288)  #24h =288 *5min
    df_5m = build_signal(df_5m, lookback=288*7, threshold=20)
    trades_5m = run_backtest(df_5m, tp=0.05, sl=0.05, trail=0.04, max_hold=288, fee=0.0007)
    analyze(trades_5m, 'BTC 5min Signals (24h factor, 7d lookback)')

    # Hourly backtest
    print('\n\nLoading hourly data...')
    df_1h = load_hourly_data('BTCUSDT', '2024-01-01')
    df_1h = calc_factor(df_1h, lookback=24)  #24h =24 *1h
    df_1h = build_signal(df_1h, lookback=24*7, threshold=20)
    trades_1h = run_backtest(df_1h, tp=0.05, sl=0.05, trail=0.04, max_hold=24, fee=0.0007)
    analyze(trades_1h, 'BTC Hourly Signals (24h factor, 7d lookback)')
