import ccxt, sqlite3, os
import pandas as pd

def main():
    print("Fetching all 3 symbols (BTC, HYPE, ZEC)...")
    exchange = ccxt.binanceusdm({'enableRateLimit': True, 'timeout': 15000})

    db_out = '/opt/xnlh/data/all_3_july.db'
    if os.path.exists(db_out):
        os.remove(db_out)

    conn = sqlite3.connect(db_out)
    conn.execute("CREATE TABLE ohlcv_1h (ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL)")
    conn.execute("CREATE TABLE open_interest (ts TEXT, symbol TEXT, oi REAL, oi_value REAL)")

    symbols = {'BTC': 'BTC/USDT:USDT', 'HYPE': 'HYPE/USDT:USDT', 'ZEC': 'ZEC/USDT:USDT'}

    for sym, symbol_full in symbols.items():
        print(f"Fetching {sym}...")
        ohlcv = exchange.fetch_ohlcv(symbol_full, timeframe='1h', limit=600)
        df_k = pd.DataFrame(ohlcv, columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
        df_k['ts'] = pd.to_datetime(df_k['ts'], unit='ms')

        for idx, row in df_k.iterrows():
            conn.execute(
                "INSERT INTO ohlcv_1h VALUES (?, ?, ?, ?, ?, ?, ?)",
                (str(row['ts']), sym, row['open'], row['high'], row['low'], row['close'], row['volume'])
            )

        try:
            oi_hist = exchange.fetch_open_interest_history(symbol_full, timeframe='1h', limit=600)
            df_o = pd.DataFrame(oi_hist)
            df_o['ts'] = pd.to_datetime(df_o['timestamp'], unit='ms')
            for idx, row in df_o.iterrows():
                conn.execute(
                    "INSERT INTO open_interest VALUES (?, ?, ?, ?)",
                    (str(row['ts']), sym, row['openInterestAmount'], row['openInterestAmount'] * df_k['close'].iloc[-1])
                )
        except Exception as e:
            print(f"OI error for {sym}: {e}")

    conn.commit()
    conn.close()
    print("[OK] all_3_july.db created successfully!")

if __name__ == '__main__':
    main()
