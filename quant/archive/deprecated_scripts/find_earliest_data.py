import sqlite3
import pandas as pd

def check_earliest_data():
    conn = sqlite3.connect('D:/XNLH/data/alpha_os.db')

    for sym in ['BTC', 'HYPE', 'ZEC']:
        oi_min = conn.execute("SELECT min(ts), max(ts), count(*) FROM open_interest WHERE symbol=?", (sym,)).fetchone()
        price_min = conn.execute("SELECT min(ts), max(ts), count(*) FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchone()
        print(f"=== {sym} Data Range ===")
        print(f"  OI    : {oi_min[0]} to {oi_min[1]} (rows: {oi_min[2]})")
        print(f"  Price : {price_min[0]} to {price_min[1]} (rows: {price_min[2]})")

    conn.close()

if __name__ == '__main__':
    check_earliest_data()
