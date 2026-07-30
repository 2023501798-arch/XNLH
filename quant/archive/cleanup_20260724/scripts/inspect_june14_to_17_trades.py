import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 85)
    print("      DEEP DIVE: JUNE 14 TO JUNE 17 TRADES & PERFORMANCE      ")
    print("=" * 85)

    db_oi = 'D:/XNLH/data/alpha_os.db'
    db_price = 'D:/XNLH/data/clean_data.db'

    conn_oi = sqlite3.connect(db_oi)
    conn_price = sqlite3.connect(db_price)

    symbols = ['BTC', 'HYPE', 'ZEC']
    start_june = '2026-06-14'
    end_june = '2026-06-18'

    engine = SLTPEngine(pos_size=1.0, fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT, max_hold=MAX_HOLD, fee=0.0002, slippage=0.0005)

    for sym in symbols:
        df_p = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol='{sym}' AND ts >= '2026-01-01' AND ts <= '{end_june}' ORDER BY ts ASC", conn_price)
        df_o = pd.read_sql_query(f"SELECT ts, oi_value AS sum_open_interest FROM open_interest WHERE symbol='{sym}' AND ts >= '2026-01-01' AND ts <= '{end_june}' ORDER BY ts ASC", conn_oi)

        if len(df_p) == 0:
            df_p = pd.read_sql_query(f"SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '2026-01-01' AND ts <= '{end_june}' ORDER BY ts ASC", conn_oi)

        df_p['ts'] = pd.to_datetime(df_p['ts']).dt.tz_localize(None)
        df_o['ts'] = pd.to_datetime(df_o['ts']).dt.tz_localize(None)

        merged = pd.merge_asof(df_p.sort_values('ts'), df_o[['ts', 'sum_open_interest']].sort_values('ts'), on='ts').set_index('ts')

        merged_6h = merged.resample('6h').agg({
            'sum_open_interest': 'last',
            'open': 'first',
            'high': 'max',
            'low': 'min',
            'close': 'last',
        }).dropna()

        merged_6h['factor'] = merged_6h['sum_open_interest'].pct_change(1)
        signals = generate_signals(merged_6h)

        perf, trades, eq = engine.run(merged_6h, signals)

        print(f"\n[{sym}] Trades between June 14 and June 18:")
        max_idx = len(merged_6h) - 1
        for t in trades:
            e_idx = min(t['entry_idx'], max_idx)
            x_idx = min(t['exit_idx'], max_idx)
            e_ts = merged_6h.index[e_idx]
            x_ts = merged_6h.index[x_idx]
            if e_ts >= pd.to_datetime(start_june) and e_ts <= pd.to_datetime(end_june):
                direction_str = 'LONG' if t['direction'] == 1 else 'SHORT'
                print(f"  Entry: {e_ts} ({direction_str}) @ {t['entry_price']:.2f}  --->  Exit: {x_ts} @ {t['exit_price']:.2f} ({t['exit_type']}) PnL: {t['return']*100:+.2f}%")

    conn_oi.close()
    conn_price.close()

if __name__ == '__main__':
    main()
