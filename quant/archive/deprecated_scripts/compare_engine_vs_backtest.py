import sqlite3
import pandas as pd
import numpy as np

def compare_engine_vs_backtest():
    conn = sqlite3.connect('D:/XNLH/data/alpha_os.db')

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

        # Let's inspect factor at 2026-07-24 12:00:00 UTC
        target_ts = pd.to_datetime('2026-07-24 12:00:00')
        idx = factor.index.get_loc(target_ts)

        current = factor.iloc[idx]
        window = factor.iloc[idx-24:idx]

        p_high = np.percentile(window, 80)
        p_low = np.percentile(window, 20)

        sig = 'LONG' if current >= p_high else ('SHORT' if current <= p_low else 'FLAT')

        print(f"=== {sym} at {target_ts} UTC ===")
        print(f"Current Factor: {current:+.8f}")
        print(f"Window Min: {window.min():+.8f}, Max: {window.max():+.8f}")
        print(f"p_high (80%): {p_high:+.8f}")
        print(f"p_low (20%):  {p_low:+.8f}")
        print(f"Calculated Signal: {sig}")

    conn.close()

if __name__ == '__main__':
    compare_engine_vs_backtest()
