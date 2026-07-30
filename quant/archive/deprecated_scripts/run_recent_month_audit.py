"""
Recent Month Strategy Performance Audit
=======================================
Audits the performance of oiv_chg_6h strategy using the exact production backtest logic over:
1. Recent 30 Days (2026-06-20 ~ 2026-07-20)
2. Year 2026 To Date (2026-01-01 ~ 2026-07-20)
3. Full History (2025-01-01 ~ 2026-07-20)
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

def load_data(symbol, start_date=None, end_date=None):
    """Load OI and price data, calculate 6H factor, and slice by date range."""
    conn_oi = sqlite3.connect(DB_ALPHA_OS)
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn_oi, params=(symbol,))
    conn_oi.close()

    if len(oi) == 0:
        return None

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts')

    conn_price = sqlite3.connect(DB_ALPHA_OS)
    price = pd.read_sql(f'SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol="{symbol}" ORDER BY ts', conn_price)
    conn_price.close()

    if len(price) == 0:
        return None

    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts')

    merged = oi.join(price, how='inner').dropna()

    merged_6h = merged.resample('6h').agg({
        'oi_value': 'last',
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
    }).dropna()

    merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)

    if start_date or end_date:
        merged_6h = merged_6h[start_date:end_date]

    return merged_6h

def generate_signals(data):
    """Generate 6H percentile signals."""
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

def run_audit_for_period(start_date, end_date, period_name):
    print(f"\n======================================================================")
    print(f" 📊 AUDIT PERIOD: {period_name}")
    print(f" Date Range: {start_date or 'Start'} ~ {end_date or 'End'}")
    print(f"======================================================================")

    all_trades = []
    symbol_stats = {}

    for symbol in SYMBOLS:
        weight = ALLOCATION_WEIGHTS.get(symbol, 0.33)
        data = load_data(symbol, start_date, end_date)
        if data is None or len(data) < LOOKBACK + 5:
            continue

        signals = generate_signals(data)
        df = data[['open', 'high', 'low', 'close']].copy()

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
        symbol_stats[symbol] = results
        if trades:
            for t in trades:
                t['symbol'] = symbol
                all_trades.append(t)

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
    for symbol, res in symbol_stats.items():
        if res and res.get('Trades', 0) > 0:
            print(f"   • {symbol:5s} | Trades: {res['Trades']:3d} | WR: {res['WR%']:5.1f}% | PF: {res.get('PF',0):4.2f} | TotalRet: {res['TotalRet%']:+6.2f}% | MDD: {res['MDD%']:5.2f}%")
        else:
            print(f"   • {symbol:5s} | Trades:   0")

if __name__ == '__main__':
    print("🚀 Running Multi-Period Strategy Performance Audit...")
    run_audit_for_period('2026-06-20', '2026-07-25', 'Recent 30 Days (Last 1 Month)')
    run_audit_for_period('2026-01-01', '2026-07-25', 'Year 2026 To Date (YTD)')
    run_audit_for_period('2025-01-01', '2026-07-25', 'Full Period (All History 2025-2026)')
