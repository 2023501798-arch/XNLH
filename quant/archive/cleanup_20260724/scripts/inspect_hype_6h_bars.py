import sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')
from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 75)
    print("      HYPE & ALL SYMBOLS TODAY BACKTEST EXITS VERIFICATION      ")
    print("=" * 75)

    db_path = 'quant/data/all_3_july.db'
    conn = sqlite3.connect(db_path)

    symbols = ['HYPE', 'BTC', 'ZEC']
    weights = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}

    for sym in symbols:
        df_k = pd.read_sql_query("SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts ASC", conn, params=(sym,))
        df_o = pd.read_sql_query("SELECT ts, oi AS sum_open_interest FROM open_interest WHERE symbol=? ORDER BY ts ASC", conn, params=(sym,))

        if df_k.empty or df_o.empty:
            continue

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
            fixed_sl=FIXED_SL,
            trailing_sl=TRAILING_SL,
            take_profit=TAKE_PROFIT,
            pos_size=weights[sym],
            fee=FEE,
            max_hold=MAX_HOLD,
            bars_per_year=1460,
        )

        results, trades, equity = engine.run(merged_6h[['open', 'high', 'low', 'close']], signals)
        
        print(f"\n{sym} Latest Backtest Trades:")
        sym_trades = []
        for t in trades:
            e_idx = t['entry_idx']
            x_idx = t['exit_idx']
            e_time = merged_6h.index[e_idx] if e_idx < len(merged_6h.index) else 'N/A'
            x_time = merged_6h.index[x_idx] if x_idx < len(merged_6h.index) else 'N/A'
            dir_str = 'LONG' if t['direction'] == 1 else 'SHORT'
            ret = (t['exit_price'] / t['entry_price'] - 1) if t['direction'] == 1 else (1 - t['exit_price'] / t['entry_price'])
            net_ret = ret - FEE * 2
            sym_trades.append({
                'entry_time': str(e_time),
                'exit_time': str(x_time),
                'direction': dir_str,
                'entry_price': round(t['entry_price'], 3),
                'exit_price': round(t['exit_price'], 3),
                'exit_type': t['exit_type'],
                'net_ret': f"{net_ret*100:+.2f}%"
            })
        
        df_tr = pd.DataFrame(sym_trades).sort_values('entry_time', ascending=False)
        print(df_tr.head(5).to_string(index=False))

    conn.close()

if __name__ == '__main__':
    main()
