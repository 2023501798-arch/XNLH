import sys, os
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, '/opt/xnlh/quant')
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')

from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE
import pandas as pd
import numpy as np
import sqlite3

def run_today_live_backtest():
    print("=" * 75)
    print("      TODAY REAL DATA BACKTEST VERIFICATION (2026-07-22)      ")
    print("=" * 75)

    symbols = ['BTC', 'HYPE', 'ZEC']
    weights = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}

    db_path = '/opt/xnlh/data/alpha_os.db' if os.path.exists('/opt/xnlh/data/alpha_os.db') else 'data/alpha_os.db'
    conn = sqlite3.connect(db_path)

    today_trades = []

    for sym in symbols:
        df_ohlcv = pd.read_sql_query(
            "SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts ASC",
            conn, params=(sym,)
        )
        df_oi = pd.read_sql_query(
            "SELECT ts, oi AS sum_open_interest FROM open_interest WHERE symbol=? ORDER BY ts ASC",
            conn, params=(sym,)
        )
        if df_ohlcv.empty or df_oi.empty:
            continue

        df_ohlcv['ts'] = pd.to_datetime(df_ohlcv['ts'])
        df_oi['ts'] = pd.to_datetime(df_oi['ts'])
        df = pd.merge_asof(df_ohlcv.sort_values('ts'), df_oi.sort_values('ts'), on='ts').set_index('ts')
        df['factor'] = df['sum_open_interest'].pct_change(6)

        signals = generate_signals(df)
        df_price = df[['open', 'high', 'low', 'close']].copy()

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
        
        today_start_ts = pd.to_datetime('2026-07-22 00:00:00')
        for t in trades:
            e_idx = t['entry_idx']
            x_idx = t['exit_idx']
            if e_idx < len(df_price.index) and x_idx < len(df_price.index):
                entry_time = df_price.index[e_idx]
                exit_time = df_price.index[x_idx]
                if entry_time >= today_start_ts or exit_time >= today_start_ts:
                    ret = (t['exit_price'] / t['entry_price'] - 1) if t['direction'] == 1 else (1 - t['exit_price'] / t['entry_price'])
                    net_ret = ret - FEE * 2
                    today_trades.append({
                        'symbol': sym,
                        'entry_time': str(entry_time),
                        'exit_time': str(exit_time),
                        'direction': 'LONG' if t['direction'] == 1 else 'SHORT',
                        'entry_price': round(t['entry_price'], 3),
                        'exit_price': round(t['exit_price'], 3),
                        'exit_type': t['exit_type'],
                        'net_ret': round(net_ret * 100, 2),
                        'portfolio_pnl': round(net_ret * weights[sym] * 100, 2)
                    })

    conn.close()

    if not today_trades:
        print("No trades triggered in backtest for today.")
        return

    trades_df = pd.DataFrame(today_trades).sort_values('entry_time')

    print("\n" + "=" * 75)
    print("      TODAY BACKTEST TRADES LISTING (STANDARD ENGINE)      ")
    print("=" * 75)
    print(trades_df.to_string(index=False))
    print("=" * 75)

if __name__ == '__main__':
    run_today_live_backtest()
