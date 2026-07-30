import sqlite3
import pandas as pd

def check_1400_data():
    conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
    print("=== open_interest entries for 2026-07-25 ===")
    df_oi = pd.read_sql("SELECT symbol, count(*), min(ts), max(ts) FROM open_interest WHERE ts >= '2026-07-25' GROUP BY symbol", conn)
    print(df_oi)

    print("\n=== ohlcv_1h entries for 2026-07-25 ===")
    df_p = pd.read_sql("SELECT symbol, count(*), min(ts), max(ts) FROM ohlcv_1h WHERE ts >= '2026-07-25' GROUP BY symbol", conn)
    print(df_p)

    print("\n=== BTC open_interest tail (last 10) ===")
    df_btc = pd.read_sql("SELECT ts, oi_value FROM open_interest WHERE symbol='BTC' ORDER BY ts DESC LIMIT 10", conn)
    print(df_btc)

    print("\n=== HYPE open_interest tail (last 10) ===")
    df_hype = pd.read_sql("SELECT ts, oi_value FROM open_interest WHERE symbol='HYPE' ORDER BY ts DESC LIMIT 10", conn)
    print(df_hype)

    print("\n=== ZEC open_interest tail (last 10) ===")
    df_zec = pd.read_sql("SELECT ts, oi_value FROM open_interest WHERE symbol='ZEC' ORDER BY ts DESC LIMIT 10", conn)
    print(df_zec)

    conn.close()

if __name__ == '__main__':
    check_1400_data()
