import ccxt, sqlite3, os
import pandas as pd

def main():
    print("=" * 70)
    print("      SERVER FETCHING ALL 3 SYMBOLS (BTC, HYPE, ZEC) DATA      ")
    print("=" * 70)

    exchange = ccxt.binanceusdm({'enableRateLimit': True, 'timeout': 15000})
    db_out = '/opt/xnlh/data/full_july_data.db'
    conn = sqlite3.connect(db_out)

    conn.execute("CREATE TABLE IF NOT EXISTS ohlcv_1h (ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, PRIMARY KEY (ts, symbol))")
    conn.execute("CREATE TABLE IF NOT EXISTS open_interest (ts TEXT, symbol TEXT, oi REAL, oi_value REAL, PRIMARY KEY (ts, symbol))")

    symbols = {'BTC': 'BTC/USDT:USDT', 'HYPE': 'HYPE/USDT:USDT', 'ZEC': 'ZEC/USDT:USDT'}

    for sym, symbol_full in symbols.items():
        print(f"Fetching 1H KLines for {sym} ({symbol_full})...")
        try:
            ohlcv = exchange.fetch_ohlcv(symbol_full, timeframe='1h', limit=600)
            df_k = pd.DataFrame(ohlcv, columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
            df_k['ts'] = pd.to_datetime(df_k['ts'], unit='ms')

            for idx, row in df_k.iterrows():
                conn.execute(
                    "INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (str(row['ts']), sym, row['open'], row['high'], row['low'], row['close'], row['volume'])
                )
            print(f"  [OK] Saved {len(df_k)} KLine records for {sym}")

            print(f"Fetching Open Interest for {sym}...")
            oi_hist = exchange.fetch_open_interest_history(symbol_full, timeframe='1h', limit=600)
            df_o = pd.DataFrame(oi_hist)
            df_o['ts'] = pd.to_datetime(df_o['timestamp'], unit='ms')
            for idx, row in df_o.iterrows():
                conn.execute(
                    "INSERT OR REPLACE INTO open_interest (ts, symbol, oi, oi_value) VALUES (?, ?, ?, ?)",
                    (str(row['ts']), sym, row['openInterestAmount'], row['openInterestAmount'] * df_k['close'].iloc[-1])
                )
            print(f"  [OK] Saved {len(df_o)} OI records for {sym}")
        except Exception as e:
            print(f"  [ERROR] Failed to fetch {sym}: {e}")

    conn.commit()
    conn.close()
    print("\n[SUCCESS] full_july_data.db with ALL 3 SYMBOLS successfully generated on server!")

if __name__ == '__main__':
    main()
