import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals

def main():
    print("=" * 85)
    print("      FINAL 1-TO-1 MATCHING FOR ALL 9 LIVE SIGNALS ON 2026-07-22      ")
    print("=" * 85)

    db_path = 'quant/data/all_3_july.db'
    conn = sqlite3.connect(db_path)

    node_utc_map = {
        '08:00 (BJ) / 00:00 (UTC)': '2026-07-22 00:00:00+00:00',
        '14:00 (BJ) / 06:00 (UTC)': '2026-07-22 06:00:00+00:00',
        '20:00 (BJ) / 12:00 (UTC)': '2026-07-22 12:00:00+00:00',
    }

    # Signal mapping: 1 -> LONG, -1 -> SHORT, 0 -> FLAT
    sig_str_map = {1: 'LONG', -1: 'SHORT', 0: 'FLAT'}

    for node_name, utc_str in node_utc_map.items():
        print(f"\n--- NODE: {node_name} ---")
        ts = pd.to_datetime(utc_str)
        for sym in ['BTC', 'HYPE', 'ZEC']:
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

            target_idx = merged_6h.index.get_loc(ts)
            # In engine.py: signal evaluated at target_idx-1 (closed bar)
            sig_val = signals.iloc[target_idx - 1]
            factor_val = merged_6h['factor'].iloc[target_idx - 1]

            print(f"  [{sym}] Backtest Signal: {sig_str_map[sig_val]:<5} (score={factor_val:+.4f})")

    conn.close()

if __name__ == '__main__':
    main()
