import sqlite3, os
import pandas as pd
import numpy as np

def main():
    print("=" * 75)
    print("      BTC EXACT 24-BAR WINDOW (20% PERCENTILE) CHECK AT 00:00 UTC      ")
    print("=" * 75)

    db_path = 'quant/data/all_3_july.db'
    conn = sqlite3.connect(db_path)

    df_k = pd.read_sql_query("SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts ASC", conn)
    df_o = pd.read_sql_query("SELECT ts, oi AS sum_open_interest FROM open_interest WHERE symbol='BTC' ORDER BY ts ASC", conn)

    df_k['ts'] = pd.to_datetime(df_k['ts'], utc=True)
    df_o['ts'] = pd.to_datetime(df_o['ts'], utc=True)

    merged = pd.merge_asof(df_k.sort_values('ts'), df_o[['ts', 'sum_open_interest']].sort_values('ts'), on='ts').set_index('ts')

    merged_6h = merged.resample('6h').agg({
        'sum_open_interest': 'last',
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
    }).dropna()

    merged_6h['factor'] = merged_6h['sum_open_interest'].pct_change(1)
    factor = merged_6h['factor'].dropna()

    # Find the index of 2026-07-22 00:00:00
    target_ts = pd.to_datetime('2026-07-22 00:00:00+00:00')
    target_idx = factor.index.get_loc(target_ts)

    LOOKBACK = 24
    THRESHOLD = 20

    current = factor.iloc[target_idx]
    window = factor.iloc[target_idx - LOOKBACK:target_idx]

    p_high = np.percentile(window, 100 - THRESHOLD)
    p_low = np.percentile(window, THRESHOLD)

    print(f"Target Timestamp : {target_ts}")
    print(f"Current Factor   : {current:.6f} ({current*100:+.2f}%)")
    print(f"Window 24 Bars   : {len(window)} bars ({window.index[0]} -> {window.index[-1]})")
    print(f"p_high (80%)     : {p_high:.6f} ({p_high*100:+.2f}%)")
    print(f"p_low  (20%)     : {p_low:.6f} ({p_low*100:+.2f}%)")

    if current >= p_high:
        sig = 1
    elif current <= p_low:
        sig = -1
    else:
        sig = 0

    print(f"\nExact Result at 2026-07-22 00:00 UTC:")
    print(f"  Signal = {sig} (current={current*100:+.2f}% vs p_low={p_low*100:+.2f}%)")

    conn.close()

if __name__ == '__main__':
    main()
