"""
Server Latest Backtest Audit (Using Full Server Data in alpha_os.db)
====================================================================
Runs backtest directly on the server using up-to-date ohlcv_1h & open_interest from alpha_os.db
to accurately reflect the past 7 days (2026-07-18 ~ 2026-07-25).
"""
import sys
import os
import sqlite3
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, '/opt/xnlh')

from backtest.engine import SLTPEngine

LOOKBACK = 24
THRESHOLD = 20
FIXED_SL = 0.05
TRAILING_SL = 0.04
TAKE_PROFIT = 0.05
MAX_HOLD = 4
FEE = 0.0007
DB_ALPHA_OS = '/opt/xnlh/data/alpha_os.db'

SYMBOLS = ['BTC', 'HYPE', 'ZEC']
ALLOCATION_WEIGHTS = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}

def load_data_from_server(symbol):
    conn = sqlite3.connect(DB_ALPHA_OS)
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(symbol,))
    price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(symbol,))
    conn.close()

    if len(oi) == 0 or len(price) == 0:
        return None

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts').sort_index()

    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts').sort_index()

    merged = oi.join(price, how='inner').dropna()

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

def main():
    print("==========================================================================================")
    print(" 📊 SERVER LIVE DATA BACKTEST AUDIT (PAST 7 DAYS)")
    print("==========================================================================================")

    data_map = {}
    for s in SYMBOLS:
        df = load_data_from_server(s)
        if df is not None:
            data_map[s] = df
            print(f" Loaded {s:5s}: {len(df)} 6H bars | {df.index.min()} ~ {df.index.max()}")

    # Audit Past 7 Days (2026-07-18 ~ 2026-07-25)
    print("\n------------------------------------------------------------------------------------------")
    print(" 📌 AUDIT PERIOD: Past 7 Days (2026-07-18 ~ 2026-07-25)")
    print("------------------------------------------------------------------------------------------")
    
    all_7d_trades = []
    for s, df in data_map.items():
        weight = ALLOCATION_WEIGHTS.get(s, 0.33)
        signals = generate_signals(df)
        engine = SLTPEngine(
            fixed_sl=FIXED_SL,
            trailing_sl=TRAILING_SL,
            take_profit=TAKE_PROFIT,
            pos_size=weight,
            fee=FEE,
            max_hold=MAX_HOLD,
            bars_per_year=1460,
        )
        results, trades, equity = engine.run(df[['open', 'high', 'low', 'close']], signals)
        if trades:
            for t in trades:
                exit_ts = df.index[t['exit_idx']]
                if exit_ts >= pd.to_datetime('2026-07-18'):
                    t['symbol'] = s
                    t['exit_ts'] = exit_ts
                    all_7d_trades.append(t)

    if not all_7d_trades:
        print(" No trades in past 7 days.")
    else:
        tdf = pd.DataFrame(all_7d_trades)
        win_rate = (tdf['return'] > 0).mean() * 100
        tot_ret = tdf['return'].sum() * 100
        print(f" Total Trades: {len(tdf):2d}  |  WinRate: {win_rate:5.1f}%  |  TotalReturn: {tot_ret:+7.2f}%\n")
        for t in all_7d_trades:
            print(f"   [{t['exit_ts']}] {t['symbol']:5s} dir={t['direction']:2d} return={t['return']*100:+6.2f}% exit_type={t['exit_type']}")

if __name__ == '__main__':
    main()
