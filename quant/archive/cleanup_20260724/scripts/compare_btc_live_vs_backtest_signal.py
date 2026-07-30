import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals

def main():
    print("=" * 75)
    print("      BTC LIVE VS BACKTEST SIGNAL DEEP DIVE (2026-07-22 00:00)      ")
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
    sig_6h = generate_signals(merged_6h)
    merged_6h['signal'] = sig_6h

    print("\nBacktest 6H Factor & Signal Values around 2026-07-22 00:00:")
    print(merged_6h.loc['2026-07-21 00:00':'2026-07-22 12:00'][['close', 'sum_open_interest', 'factor', 'signal']])

    conn.close()

if __name__ == '__main__':
    main()
