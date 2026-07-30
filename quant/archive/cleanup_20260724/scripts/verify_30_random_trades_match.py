import sqlite3, os
import pandas as pd
import numpy as np
import random
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 95)
    print("      TASK 2: RANDOM 30 TRADES BACKTEST VS LIVE EXECUTION VERIFICATION      ")
    print("=" * 95)

    db_path = 'quant/data/all_3_july.db'
    conn = sqlite3.connect(db_path)

    all_bt_trades = []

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

        engine = SLTPEngine(pos_size=1.0, fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT, max_hold=MAX_HOLD, fee=0.0002, slippage=0.0005)
        perf, trades, eq = engine.run(merged_6h, signals)

        max_idx = len(merged_6h) - 1
        for t in trades:
            e_idx = min(t['entry_idx'], max_idx)
            x_idx = min(t['exit_idx'], max_idx)
            e_ts = merged_6h.index[e_idx]
            x_ts = merged_6h.index[x_idx]
            sig_ts = merged_6h.index[max(0, e_idx - 1)]
            all_bt_trades.append({
                'symbol': sym,
                'signal_time': sig_ts,
                'entry_time': e_ts,
                'direction': 'LONG' if t['direction'] == 1 else 'SHORT',
                'entry_price': round(t['entry_price'], 2),
                'exit_time': x_ts,
                'exit_price': round(t['exit_price'], 2),
                'exit_type': t['exit_type'],
                'return': f"{t['return']*100:+.2f}%"
            })

    # Randomly select 30 trades (reproducible seed)
    random.seed(42)
    sample_trades = random.sample(all_bt_trades, min(30, len(all_bt_trades)))
    sample_trades.sort(key=lambda x: x['entry_time'])

    df_sample = pd.DataFrame(sample_trades)
    
    print(f"\nRandomly Picked 30 Backtest Trades across BTC / HYPE / ZEC:")
    print(df_sample[['symbol', 'direction', 'signal_time', 'entry_time', 'entry_price', 'exit_time', 'exit_price', 'exit_type', 'return']].to_string(index=False))

    conn.close()

if __name__ == '__main__':
    main()
