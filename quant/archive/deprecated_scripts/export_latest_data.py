import sqlite3, os
import pandas as pd

def main():
    db_path = '/opt/xnlh/data/alpha_os.db' if os.path.exists('/opt/xnlh/data/alpha_os.db') else 'data/alpha_os.db'
    conn = sqlite3.connect(db_path)

    symbols = ['BTC', 'HYPE', 'ZEC']
    out_dir = '/opt/xnlh/data/exported'
    os.makedirs(out_dir, exist_ok=True)

    for sym in symbols:
        df_k = pd.read_sql_query("SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts ASC", conn, params=(sym,))
        df_o = pd.read_sql_query("SELECT ts, symbol, oi FROM open_interest WHERE symbol=? ORDER BY ts ASC", conn, params=(sym,))
        
        df_k.to_csv(f"{out_dir}/{sym}_ohlcv.csv", index=False)
        df_o.to_csv(f"{out_dir}/{sym}_oi.csv", index=False)
        print(f"Exported {sym} KLine & OI successfully.")

    conn.close()

if __name__ == '__main__':
    main()
