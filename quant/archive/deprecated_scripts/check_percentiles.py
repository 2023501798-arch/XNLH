import sqlite3
import pandas as pd
import numpy as np

def check_pct():
    conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

    for sym in ['BTC', 'HYPE', 'ZEC']:
        oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(sym,))
        oi['ts'] = pd.to_datetime(oi['ts'])
        oi = oi.set_index('ts')

        price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(sym,))
        price['ts'] = pd.to_datetime(price['ts'])
        price = price.set_index('ts')

        merged = oi.join(price, how='inner').dropna()
        merged_6h = merged.resample('6h').agg({
            'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'
        }).dropna()
        merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)
        factor = merged_6h['factor'].dropna()

        target_ts = pd.to_datetime('2026-07-25 00:00:00')
        idx = factor.index.get_loc(target_ts)
        current = factor.iloc[idx]
        window = factor.iloc[idx-24:idx]

        percentile = (window < current).mean() * 100
        p_high = np.percentile(window, 80)
        p_low = np.percentile(window, 20)

        sig = 'LONG' if current >= p_high else ('SHORT' if current <= p_low else 'FLAT')

        print(f"=== {sym} at {target_ts} UTC (14:00 CST) ===")
        print(f"  Factor Value : {current:+.8f}")
        print(f"  Percentile   : {percentile:.1f}%")
        print(f"  Signal       : {sig}\n")

    conn.close()

if __name__ == '__main__':
    check_pct()
