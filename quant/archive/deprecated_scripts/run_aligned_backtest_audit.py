"""
Aligned Backtest Audit (Recent 7 Days & 30 Days)
=================================================
Runs the 100% aligned backtest engine using 1H-resampled 6H bars.
Measures performance over:
1. Recent 7 Days (2026-07-18 ~ 2026-07-25)
2. Recent 30 Days (2026-06-25 ~ 2026-07-25)
3. Full Year 2026
"""
import sys
import os
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from config.settings import DB_ALPHA_OS, DB_CLEAN_DATA, SYMBOLS, PRICE_MAP, RISK_PARAMS, ALLOCATION_WEIGHTS
from backtest.engine import SLTPEngine

LOOKBACK = 24
THRESHOLD = 20
FIXED_SL = RISK_PARAMS['fixed_sl']
TRAILING_SL = RISK_PARAMS['trailing_sl']
TAKE_PROFIT = RISK_PARAMS['take_profit']
MAX_HOLD = 4
FEE = 0.0007

def load_data_aligned(symbol):
    """Load OI and price data, resample to 1H first, then 6H (100% aligned with alpha_engine.py)."""
    conn_oi = sqlite3.connect(DB_ALPHA_OS)
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn_oi, params=(symbol,))
    conn_oi.close()

    if len(oi) == 0:
        return None

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts').sort_index()

    conn_price = sqlite3.connect(DB_CLEAN_DATA)
    price_symbol = PRICE_MAP.get(symbol, f'{symbol}-BINANCE')
    price = pd.read_sql(f'SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol="{price_symbol}" ORDER BY ts', conn_price)
    conn_price.close()

    if len(price) == 0:
        return None

    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts').sort_index()

    merged = oi.join(price, how='inner').dropna()

    # Align to 1H then 6H
    merged_1h = merged.resample('1h').last().dropna()
    merged_6h = merged_1h.resample('6h').agg({
        'oi_value': 'last',
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
    }).dropna()

    merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)
    return merged_6h

def generate_signals(data):
    factor = data['factor'].dropna()

    if len(factor) < LOOKBACK + 1:
        return pd.Series(0, index=data.index, name='signal')

    signals = pd.Series(0, index=factor.index, name='signal')

    for i in range(LOOKBACK, len(factor)):
        current = factor.iloc[i]
        window = factor.iloc[i - LOOKBACK:i]

        if len(window) < 10:
            continue

        p_high = np.percentile(window, 100 - THRESHOLD)
        p_low = np.percentile(window, THRESHOLD)

        if current >= p_high:
            signals.iloc[i] = 1
        elif current <= p_low:
            signals.iloc[i] = -1

    return signals

def run_aligned_audit_for_period(start_date, end_date, period_name):
    print(f"\n======================================================================")
    print(f" 📊 100% ALIGNED AUDIT PERIOD: {period_name}")
    print(f" Date Range: {start_date or 'Start'} ~ {end_date or 'End'}")
    print(f"======================================================================")

    all_trades = []
    symbol_stats = {}

    for symbol in SYMBOLS:
        weight = ALLOCATION_WEIGHTS.get(symbol, 0.33)
        full_data = load_data_aligned(symbol)
        if full_data is None or len(full_data) < LOOKBACK + 10:
            continue

        signals = generate_signals(full_data)
        df = full_data[['open', 'high', 'low', 'close']].copy()

        engine = SLTPEngine(
            fixed_sl=FIXED_SL,
            trailing_sl=TRAILING_SL,
            take_profit=TAKE_PROFIT,
            pos_size=weight,
            fee=FEE,
            max_hold=MAX_HOLD,
            bars_per_year=1460,
        )

        results, trades, equity = engine.run(df, signals)
        
        # Filter trades by date range
        if trades:
            for t in trades:
                exit_ts = df.index[t['exit_idx']]
                in_range = True
                if start_date and exit_ts < pd.to_datetime(start_date):
                    in_range = False
                if end_date and exit_ts > pd.to_datetime(end_date):
                    in_range = False
                if in_range:
                    t['symbol'] = symbol
                    t['exit_ts'] = exit_ts
                    all_trades.append(t)

        symbol_stats[symbol] = results

    if not all_trades:
        print(" No trades in this period.")
        return

    trades_df = pd.DataFrame(all_trades)
    win_rate = (trades_df['return'] > 0).mean() * 100
    total_ret = trades_df['return'].sum() * 100
    gross_profit = trades_df[trades_df['return'] > 0]['return'].sum()
    gross_loss = abs(trades_df[trades_df['return'] < 0]['return'].sum())
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else np.inf
    avg_ret = trades_df['return'].mean() * 100

    print(f" Total Trades:      {len(trades_df):d}")
    print(f" Win Rate:          {win_rate:.2f}%")
    print(f" Profit Factor (PF):{profit_factor:.2f}")
    print(f" Total Return:      {total_ret:+.2f}%")
    print(f" Avg PnL / Trade:   {avg_ret:+.2f}%")
    print("\n [Per Symbol Breakdown]")
    for symbol in SYMBOLS:
        st = trades_df[trades_df['symbol'] == symbol]
        if len(st) > 0:
            sw_win = (st['return'] > 0).mean() * 100
            sw_ret = st['return'].sum() * 100
            print(f"   • {symbol:5s} | Trades: {len(st):3d} | WinRate: {sw_win:5.1f}% | TotalReturn: {sw_ret:+6.2f}%")
        else:
            print(f"   • {symbol:5s} | Trades:   0")

if __name__ == '__main__':
    print("🚀 Running 100% Aligned Strategy Backtest Audit...")
    run_aligned_audit_for_period('2026-07-18', '2026-07-25', 'Recent 7 Days (最近一个星期)')
    run_aligned_audit_for_period('2026-06-25', '2026-07-25', 'Recent 30 Days (最近一个月)')
    run_aligned_audit_for_period('2026-01-01', '2026-07-25', 'Year 2026 To Date (YTD)')
