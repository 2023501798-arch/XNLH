import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 75)
    print("      CORRECTED 6H BACKTEST ALIGNMENT VERIFICATION      ")
    print("=" * 75)

    db_path = 'quant/data/all_3_july.db'
    conn = sqlite3.connect(db_path)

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

        engine = SLTPEngine(
            pos_size=1.0,
            fixed_sl=FIXED_SL,
            trailing_sl=TRAILING_SL,
            take_profit=TAKE_PROFIT,
            max_hold=MAX_HOLD,
            cost=FEE
        )

        perf, trades, eq = engine.run(merged_6h, signals)

        print(f"\n[{sym}] Trades in Backtest around Today:")
        for t in trades:
            e_ts = merged_6h.index[t['entry_idx']]
            x_ts = merged_6h.index[t['exit_idx']]
            if e_ts >= pd.to_datetime('2026-07-20 00:00:00+00:00'):
                direction_str = 'LONG' if t['direction'] == 1 else 'SHORT'
                print(f"  Entry: {e_ts} ({direction_str}) @ {t['entry_price']:.2f}  --->  Exit: {x_ts} @ {t['exit_price']:.2f} ({t['exit_type']}) PnL: {t['return']*100:+.2f}%")

    conn.close()

if __name__ == '__main__':
    main()
