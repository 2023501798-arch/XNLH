import sqlite3, os
import pandas as pd

def main():
    db_path = 'quant/data/all_3_july.db'
    conn = sqlite3.connect(db_path)

    for table in ['ohlcv_1h', 'open_interest']:
        for sym in ['BTC', 'HYPE', 'ZEC']:
            df = pd.read_sql_query(f"SELECT min(ts) as min_ts, max(ts) as max_ts, count(*) as cnt FROM {table} WHERE symbol='{sym}'", conn)
            print(f"Table: {table} | Symbol: {sym} | Min: {df['min_ts'].iloc[0]} | Max: {df['max_ts'].iloc[0]} | Count: {df['cnt'].iloc[0]}")

    conn.close()

if __name__ == '__main__':
    main()
