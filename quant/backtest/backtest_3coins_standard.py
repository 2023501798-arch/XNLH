"""
3-Coin Backtest using SLTPEngine
================================
Standard engine with correct parameters.
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3
import pandas as pd
import numpy as np
from backtest.engine import SLTPEngine


def load_data(symbol, start='2025-05-30'):
    """Load OI and price data."""
    db_oi = sqlite3.connect('D:/XNLH/data/binance_metrics.db')
    db_p = sqlite3.connect('D:/XNLH/data/clean_data.db')

    oi_map = {'BTC': 'BTCUSDT', 'HYPE': 'HYPEUSDT', 'ZEC': 'ZECUSDT'}
    price_map = {'BTC': 'BTC-BINANCE', 'HYPE': 'HYPE-BINANCE', 'ZEC': 'ZEC-BINANCE'}

    # OI (5min -> hourly)
    oi = pd.read_sql(f'SELECT ts, oi_value FROM metrics_5m WHERE symbol="{oi_map[symbol]}" AND ts>="{start}" ORDER BY ts', db_oi)
    oi['ts'] = pd.to_datetime(oi['ts'])
    oi.set_index('ts', inplace=True)
    oi_h = oi.resample('1h').last().dropna()

    # Price (1H)
    p = pd.read_sql(f'SELECT ts, open, high, low, close, volume FROM ohlc_1h WHERE symbol="{price_map[symbol]}" AND ts>="{start}" ORDER BY ts', db_p)
    p['ts'] = pd.to_datetime(p['ts'])
    p.set_index('ts', inplace=True)

    merged = oi_h.join(p, how='inner').dropna()
    merged['factor'] = merged['oi_value'].pct_change(24)
    merged = merged.dropna(subset=['factor'])

    db_oi.close()
    db_p.close()
    return merged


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
    return pd.Series(sig, index=df.index, dtype=int)


if __name__ == '__main__':
    # Standard engine parameters (from portfolio_v1_candidate)
    engine = SLTPEngine(
        fixed_sl=0.05,      # 5%
        trailing_sl=0.04,   # 4%
        take_profit=0.05,   # 5%
        pos_size=0.33,      # 33% per trade
        fee=0.0002,         # 0.02% Maker
        slippage=0.0005,    # 0.05%
        max_hold=24,        # 24 hours
        bars_per_year=8760, # hourly bars
        leverage=1.0,
    )

    all_trades = []

    for coin in ['BTC', 'HYPE', 'ZEC']:
        print(f'\n{"="*60}')
        print(f'  {coin} Backtest (SLTPEngine)')
        print(f'{"="*60}')

        df = load_data(coin, '2025-05-30')
        print(f'  Data: {len(df)} rows, {df.index[0]} to {df.index[-1]}')

        signal = build_signal(df, lookback=168, threshold=20)

        # Run engine (returns tuple: stats_dict, trades_list, equity_series)
        stats, trades_list, equity = engine.run(df, signal)

        if len(trades_list) == 0:
            print(f'  No trades')
            continue

        trades_df = pd.DataFrame(trades_list)
        trades_df['symbol'] = coin
        all_trades.append(trades_df)

        # Stats
        ret = trades_df['return']
        wr = (ret > 0).mean() * 100
        avg = ret.mean() * 100
        total = stats.get('total_return', 0)
        mdd = stats.get('max_drawdown', 0)

        print(f'  Trades: {len(trades_df)}')
        print(f'  Win Rate: {wr:.1f}%')
        print(f'  Avg Return: {avg:+.3f}%')
        print(f'  Total Return: {total*100:+.2f}%')
        print(f'  Max DD: {mdd*100:.2f}%')

        # Exit reasons
        if 'exit_type' in trades_df.columns:
            print(f'  Exit Reasons:')
            for reason, count in trades_df['exit_type'].value_counts().items():
                r = trades_df[trades_df['exit_type'] == reason]['return']
                print(f'    {reason}: {count} ({r.mean()*100:+.2f}%)')

    # Combined
    if all_trades:
        combined = pd.concat(all_trades, ignore_index=True)
        print(f'\n{"="*60}')
        print(f'  Combined (IC Weighted)')
        print(f'{"="*60}')

        weights = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}
        weighted_ret = []
        for _, t in combined.iterrows():
            w = weights.get(t['symbol'], 0.33)
            weighted_ret.append(t['return'] * w)

        weighted_ret = np.array(weighted_ret)
        wr = (weighted_ret > 0).mean() * 100
        avg = weighted_ret.mean() * 100

        print(f'  Trades: {len(weighted_ret)}')
        print(f'  Win Rate: {wr:.1f}%')
        print(f'  Weighted Avg Return: {avg:+.3f}%')

        # Monthly
        combined['month'] = pd.to_datetime(combined['entry_time']).dt.to_period('M')
        print(f'\n  Monthly:')
        for month in combined['month'].unique():
            mt = combined[combined['month'] == month]
            m_ret = 1.0
            for _, t in mt.iterrows():
                w = weights.get(t['symbol'], 0.33)
                m_ret *= (1 + t['return'] * w)
            print(f'    {month}: {(m_ret-1)*100:+.2f}%')
