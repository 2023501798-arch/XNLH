import sqlite3
import pandas as pd
import numpy as np

def debug_difference():
    conn_os = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

    # Load 6H factor for ZEC, HYPE, BTC
    for sym in ['BTC', 'HYPE', 'ZEC']:
        oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn_os, params=(sym,))
        oi['ts'] = pd.to_datetime(oi['ts'])
        oi = oi.set_index('ts')

        price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn_os, params=(sym,))
        price['ts'] = pd.to_datetime(price['ts'])
        price = price.set_index('ts')

        merged = oi.join(price, how='inner').dropna()

        # Method A: merged.resample('6h')
        merged_6h = merged.resample('6h').agg({
            'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'
        }).dropna()
        merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)

        # Method B: alpha_engine.py logic (oi.resample('1h').resample('6h'))
        oi_1h = oi.resample('1h').last().dropna()
        oi_6h = oi_1h.resample('6h').last().dropna()
        factor_b = oi_6h['oi_value'].pct_change(1).dropna()

        print(f"\n=== {sym} Factor Values around 2026-07-24 12:00:00 UTC ===")
        print("Method A (backtest merged):")
        print(merged_6h.loc['2026-07-24 06:00:00':'2026-07-24 18:00:00', ['oi_value', 'factor']])
        print("Method B (alpha_engine):")
        print(factor_b.loc['2026-07-24 06:00:00':'2026-07-24 18:00:00'])

    conn_os.close()

if __name__ == '__main__':
    debug_difference()
