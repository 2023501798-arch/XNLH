import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine

def main():
    print("=" * 80)
    print("      AUDIT: WHY DID OLD SCRIPTS SHOW 300%+ RETURNS?      ")
    print("=" * 80)

    db_path = 'quant/data/all_3_july.db'
    conn = sqlite3.connect(db_path)

    symbols = ['BTC', 'HYPE', 'ZEC']
    start_sub = pd.to_datetime('2026-05-22 00:00:00+00:00')
    end_sub = pd.to_datetime('2026-07-22 23:59:59+00:00')

    # 1. Unfixed Engine (No Fee, Loose Trailing SL)
    engine_old = SLTPEngine(pos_size=1.0, fixed_sl=0.05, trailing_sl=0.0, take_profit=0.05, max_hold=4, fee=0.0, slippage=0.0)

    # 2. Fixed Standard Engine (Full Fee 0.0007, Trailing SL 0.04)
    engine_new = SLTPEngine(pos_size=1.0, fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, max_hold=4, fee=0.0002, slippage=0.0005)

    print("\nComparison on Individual Symbols (May 22 - Jul 22):")
    for sym in symbols:
        df_k = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts ASC", conn)
        df_o = pd.read_sql_query(f"SELECT ts, oi AS sum_open_interest FROM open_interest WHERE symbol='{sym}' ORDER BY ts ASC", conn)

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
        signals = generate_signals(merged_6h)

        perf_old, trades_old, eq_old = engine_old.run(merged_6h, signals)
        perf_new, trades_new, eq_new = engine_new.run(merged_6h, signals)

        eq_old_sub = eq_old.loc[start_sub:end_sub]
        eq_new_sub = eq_new.loc[start_sub:end_sub]

        ret_old = (eq_old_sub.iloc[-1] - eq_old_sub.iloc[0]) / eq_old_sub.iloc[0]
        ret_new = (eq_new_sub.iloc[-1] - eq_new_sub.iloc[0]) / eq_new_sub.iloc[0]

        print(f"  [{sym}] Old Unfixed Return: {ret_old*100:+.2f}%  vs  New Corrected Return: {ret_new*100:+.2f}%")

    conn.close()

if __name__ == '__main__':
    main()
