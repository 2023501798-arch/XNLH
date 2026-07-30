import pandas as pd
import numpy as np
import sqlite3, os
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')
from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 75)
    print("      STRICT 6H RESAMPLED LOCAL BACKTEST (HYPE & BTC TODAY)      ")
    print("=" * 75)

    symbols = ['HYPE', 'BTC']
    weights = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}

    db_path = 'quant/data/full_july_data.db'
    conn = sqlite3.connect(db_path)

    for sym in symbols:
        df_k = pd.read_sql_query("SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts ASC", conn, params=(sym,))
        df_o = pd.read_sql_query("SELECT ts, oi AS sum_open_interest FROM open_interest WHERE symbol=? ORDER BY ts ASC", conn, params=(sym,))

        if df_k.empty or df_o.empty:
            continue

        df_k['ts'] = pd.to_datetime(df_k['ts'], format='mixed')
        df_o['ts'] = pd.to_datetime(df_o['ts'], format='mixed')

        df_k = df_k.set_index('ts')
        df_o = df_o.set_index('ts')

        merged = df_o.join(df_k, how='inner').dropna()

        merged_6h = merged.resample('6h').agg({
            'sum_open_interest': 'last',
            'open': 'first',
            'high': 'max',
            'low': 'min',
            'close': 'last',
        }).dropna()

        merged_6h['factor'] = merged_6h['sum_open_interest'].pct_change(1)

        signals = generate_signals(merged_6h)
        df_price = merged_6h[['open', 'high', 'low', 'close']].copy()

        engine = SLTPEngine(
            fixed_sl=FIXED_SL,
            trailing_sl=TRAILING_SL,
            take_profit=TAKE_PROFIT,
            pos_size=weights[sym],
            fee=FEE,
            max_hold=MAX_HOLD,
            bars_per_year=1460,
        )

        results, trades, equity = engine.run(df_price, signals)

        sym_trades = []
        for t in trades:
            e_idx = t['entry_idx']
            x_idx = t['exit_idx']
            if e_idx < len(df_price.index) and x_idx < len(df_price.index):
                entry_time = df_price.index[e_idx]
                exit_time = df_price.index[x_idx]
                ret = (t['exit_price'] / t['entry_price'] - 1) if t['direction'] == 1 else (1 - t['exit_price'] / t['entry_price'])
                net_ret = ret - FEE * 2
                sym_trades.append({
                    'symbol': sym,
                    'entry_time': str(entry_time),
                    'exit_time': str(exit_time),
                    'direction': 'LONG' if t['direction'] == 1 else 'SHORT',
                    'entry_price': round(t['entry_price'], 3),
                    'exit_price': round(t['exit_price'], 3),
                    'exit_type': t['exit_type'],
                    'net_ret': f"{net_ret*100:+.2f}%",
                    'portfolio_pnl': f"{net_ret * weights[sym] * 100:+.2f}%"
                })

        sym_df = pd.DataFrame(sym_trades).sort_values('entry_time', ascending=False)
        print("\n" + "=" * 75)
        print(f"      {sym} STRICT 6H BACKTEST RECENT TRADES (MOST RECENT 10)      ")
        print("=" * 75)
        print(sym_df.head(10).to_string(index=False))

    conn.close()
    print("=" * 75)

if __name__ == '__main__':
    main()
