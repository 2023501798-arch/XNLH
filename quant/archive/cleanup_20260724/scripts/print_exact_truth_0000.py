import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine

def main():
    print("=" * 80)
    print("      EXACT CODE TRACE FOR 2026-07-22 00:00 UTC TRADE (NO SPECULATION)      ")
    print("=" * 80)

    db_path = 'quant/data/all_3_july.db'
    conn = sqlite3.connect(db_path)

    # Load BTC 1h and resample to 6h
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

    # 1. Backtest Signal Generation Inspection
    signals = generate_signals(merged_6h)

    # Inspect index around 2026-07-22 00:00 UTC
    target_ts = pd.to_datetime('2026-07-22 00:00:00+00:00')
    target_idx = merged_6h.index.get_loc(target_ts)

    print("\n--- BACKTEST TRACE AT LOOP INDEX i = 2026-07-22 00:00:00 UTC ---")
    print(f"Loop Index i timestamp          : {merged_6h.index[target_idx]}")
    print(f"Loop Index i-1 timestamp        : {merged_6h.index[target_idx-1]}")
    
    # Check factor used in generate_signals for target_idx and target_idx-1
    print(f"Factor at i-1 ({merged_6h.index[target_idx-1]}) : {merged_6h['factor'].iloc[target_idx-1]:.6f}")
    print(f"Factor at i   ({merged_6h.index[target_idx]}) : {merged_6h['factor'].iloc[target_idx]:.6f}")

    print(f"Signal generated at i-1 ({merged_6h.index[target_idx-1]}) : {signals.iloc[target_idx-1]}")
    print(f"Signal generated at i   ({merged_6h.index[target_idx]}) : {signals.iloc[target_idx]}")

    # Inspect Engine loop behavior at loop step i
    new_sig_at_i = signals.iloc[target_idx - 1]
    open_at_i = merged_6h['open'].iloc[target_idx]
    close_at_i = merged_6h['close'].iloc[target_idx]

    print(f"\nInside engine.py loop at step i ({merged_6h.index[target_idx]}):")
    print(f"  engine.py Line 106: new_sig = signal.iloc[i - 1] -> value = {new_sig_at_i} (taken from {signals.index[target_idx-1]})")
    print(f"  engine.py Line 102: o = df['open'].iloc[i] -> value = {open_at_i:.2f} (taken from {merged_6h.index[target_idx]})")
    print(f"  engine.py Line 282: entry_price = o -> value = {open_at_i:.2f}")

    # Run full backtest engine and filter trades around target_ts
    engine = SLTPEngine(pos_size=1.0, fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, max_hold=4, fee=0.0002, slippage=0.0005)
    perf, trades, eq = engine.run(merged_6h, signals)

    print("\nBacktest Trades near 2026-07-22:")
    for t in trades:
        entry_t = merged_6h.index[t['entry_idx']]
        exit_t = merged_6h.index[t['exit_idx']]
        if entry_t >= pd.to_datetime('2026-07-20 00:00:00+00:00'):
            direction_str = 'LONG' if t['direction'] == 1 else 'SHORT'
            print(f"  Trade Entry Index: {t['entry_idx']} ({entry_t}) | Direction: {direction_str} | Entry Price: {t['entry_price']:.2f} | Exit Index: {t['exit_idx']} ({exit_t}) | Exit Price: {t['exit_price']:.2f} | Type: {t['exit_type']}")

    conn.close()

if __name__ == '__main__':
    main()
