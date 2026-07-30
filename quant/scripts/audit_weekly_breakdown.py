"""
Weekly Breakdown Audit (Past 30 Days) - Exact Window Sliding
============================================================
Calculates full 30-day signals with warm-up history, then groups trades by week.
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

def load_data(symbol):
    """Load full 6H factor data."""
    conn_oi = sqlite3.connect(DB_ALPHA_OS)
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn_oi, params=(symbol,))
    conn_oi.close()

    if len(oi) == 0:
        return None

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts')

    conn_price = sqlite3.connect(DB_CLEAN_DATA)
    price_symbol = PRICE_MAP.get(symbol, f'{symbol}-BINANCE')
    price = pd.read_sql(f'SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol="{price_symbol}" ORDER BY ts', conn_price)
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

def run_weekly_audit():
    print("==========================================================================================")
    print(" 📅 PAST 30 DAYS WEEK-BY-WEEK BREAKDOWN AUDIT")
    print("==========================================================================================")

    all_trades = []

    for symbol in SYMBOLS:
        weight = ALLOCATION_WEIGHTS.get(symbol, 0.33)
        data = load_data(symbol)
        if data is None or len(data) < LOOKBACK + 10:
            continue

        # Filter last 45 days data for warm-up
        cutoff = data.index.max() - pd.Timedelta(days=45)
        data = data[data.index >= cutoff]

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
        if trades:
            for t in trades:
                exit_ts = df.index[t['exit_idx']]
                if exit_ts >= pd.to_datetime('2026-06-20'):
                    t['symbol'] = symbol
                    t['exit_ts'] = exit_ts
                    all_trades.append(t)

    if not all_trades:
        print("No trades found in past 30 days.")
        return

    tdf = pd.DataFrame(all_trades)

    # Define weeks
    weeks = [
        ("Week 1 (06-20 ~ 06-26)", "2026-06-20", "2026-06-26 23:59:59"),
        ("Week 2 (06-27 ~ 07-03)", "2026-06-27", "2026-07-03 23:59:59"),
        ("Week 3 (07-04 ~ 07-10)", "2026-07-04", "2026-07-10 23:59:59"),
        ("Week 4 (07-11 ~ 07-17)", "2026-07-11", "2026-07-17 23:59:59"),
        ("Week 5 (07-18 ~ 07-25 最近一周)", "2026-07-18", "2026-07-25 23:59:59"),
    ]

    for title, s_str, e_str in weeks:
        s_dt = pd.to_datetime(s_str)
        e_dt = pd.to_datetime(e_str)

        w_df = tdf[(tdf['exit_ts'] >= s_dt) & (tdf['exit_ts'] <= e_dt)]
        print(f"\n📌 {title}")

        if len(w_df) == 0:
            print("   No trades occurred in this week.")
            continue

        win_rate = (w_df['return'] > 0).mean() * 100
        tot_ret = w_df['return'].sum() * 100
        gross_p = w_df[w_df['return'] > 0]['return'].sum()
        gross_l = abs(w_df[w_df['return'] < 0]['return'].sum())
        pf = gross_p / gross_l if gross_l > 0 else np.inf

        print(f"   Trades: {len(w_df):2d}  |  WinRate: {win_rate:5.1f}%  |  PF: {pf:5.2f}  |  TotalReturn: {tot_ret:+7.2f}%")
        
        for s in SYMBOLS:
            sw_df = w_df[w_df['symbol'] == s]
            if len(sw_df) > 0:
                sw_win = (sw_df['return'] > 0).mean() * 100
                sw_ret = sw_df['return'].sum() * 100
                print(f"     • {s:5s}: Trades {len(sw_df):2d} | WR {sw_win:5.1f}% | Ret {sw_ret:+6.2f}%")

if __name__ == '__main__':
    run_weekly_audit()
