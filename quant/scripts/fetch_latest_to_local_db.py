import ccxt, sqlite3, os
import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')
from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 75)
    print("      FETCHING LATEST KLINE & OI TO LOCAL DB      ")
    print("=" * 75)

    exchange = ccxt.binance({'options': {'defaultType': 'future'}})
    db_path = 'd:/XNLH/data/alpha_os.db' if os.path.exists('d:/XNLH/data/alpha_os.db') else '/opt/xnlh/data/alpha_os.db'
    conn = sqlite3.connect(db_path)

    symbols = {'BTC': 'BTC/USDT:USDT', 'HYPE': 'HYPE/USDT:USDT', 'ZEC': 'ZEC/USDT:USDT'}
    weights = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}

    for sym, symbol_full in symbols.items():
        print(f"Fetching latest 1H KLines for {sym}...")
        ohlcv = exchange.fetch_ohlcv(symbol_full, timeframe='1h', limit=500)
        df_k = pd.DataFrame(ohlcv, columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
        df_k['ts'] = pd.to_datetime(df_k['ts'], unit='ms')
        df_k['symbol'] = sym

        # Write to local DB
        for idx, row in df_k.iterrows():
            conn.execute(
                "INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (str(row['ts']), sym, row['open'], row['high'], row['low'], row['close'], row['volume'])
            )

        print(f"Fetching latest Open Interest for {sym}...")
        try:
            oi_hist = exchange.fetch_open_interest_history(symbol_full, timeframe='1h', limit=500)
            df_o = pd.DataFrame(oi_hist)
            df_o['ts'] = pd.to_datetime(df_o['timestamp'], unit='ms')
            df_o['symbol'] = sym
            df_o['oi'] = df_o['openInterestAmount']
            df_o['oi_value'] = df_o['openInterestAmount'] * df_k['close'].iloc[-1]
            for idx, row in df_o.iterrows():
                conn.execute(
                    "INSERT OR REPLACE INTO open_interest (ts, symbol, oi, oi_value) VALUES (?, ?, ?, ?)",
                    (str(row['ts']), sym, row['oi'], row['oi_value'])
                )
        except Exception as e:
            print(f"Error fetching OI for {sym}: {e}")

    conn.commit()
    print("\nLocal DB successfully updated to right now!")

    # Now run local backtest on today's data
    print("\n" + "=" * 75)
    print("      RUNNING LOCAL BACKTEST ON TODAY REAL DATA      ")
    print("=" * 75)

    all_recent_trades = []
    today_start_ts = pd.to_datetime('2026-07-22 00:00:00')

    for sym in symbols.keys():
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

        df_ohlcv['ts'] = pd.to_datetime(df_ohlcv['ts'], format='mixed')
        df_oi['ts'] = pd.to_datetime(df_oi['ts'], format='mixed')
        df = pd.merge_asof(df_ohlcv.sort_values('ts'), df_oi.sort_values('ts'), on='ts').set_index('ts')
        df = df[~df.index.duplicated(keep='first')]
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
        
        for t in trades:
            e_idx = t['entry_idx']
            x_idx = t['exit_idx']
            if e_idx < len(df_price.index) and x_idx < len(df_price.index):
                entry_time = df_price.index[e_idx]
                exit_time = df_price.index[x_idx]
                if entry_time >= today_start_ts or exit_time >= today_start_ts:
                    ret = (t['exit_price'] / t['entry_price'] - 1) if t['direction'] == 1 else (1 - t['exit_price'] / t['entry_price'])
                    net_ret = ret - FEE * 2
                    all_recent_trades.append({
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

    conn.close()

    if not all_recent_trades:
        print("No trades executed on 2026-07-22 in local backtest.")
        return

    trades_df = pd.DataFrame(all_recent_trades).sort_values('entry_time', ascending=False)
    print(trades_df.to_string(index=False))
    print("=" * 75)

if __name__ == '__main__':
    main()
