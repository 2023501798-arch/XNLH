import sqlite3, os
import pandas as pd

def main():
    db_path = 'quant/data/full_july_data.db'
    conn = sqlite3.connect(db_path)

    print("Counts in full_july_data.db:")
    for t in ['ohlcv_1h', 'open_interest']:
        df = pd.read_sql_query(f"SELECT symbol, COUNT(*) as cnt FROM {t} GROUP BY symbol", conn)
        print(f"Table {t}:")
        print(df)

    conn.close()

if __name__ == '__main__':
    main()
