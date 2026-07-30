import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')
from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 75)
    print("      BTC TODAY 6H BARS & SIGNALS DEEP INSPECTION      ")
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

    print("\nBTC Latest 6H Bars (Past 10 Bars):")
    print(merged_6h.tail(10)[['open', 'high', 'low', 'close', 'sum_open_interest', 'factor']])

    signals = generate_signals(merged_6h)
    
    print("\nBTC Signals Generated in 6H Backtest (Past 10 Bars):")
    merged_6h['signal'] = signals
    print(merged_6h.tail(10)[['close', 'factor', 'signal']])

    conn.close()

if __name__ == '__main__':
    main()
