import sqlite3, os
import pandas as pd

def main():
    db_oi = 'D:/XNLH/data/alpha_os.db'
    db_price = 'D:/XNLH/data/clean_data.db'

    conn_oi = sqlite3.connect(db_oi)
    conn_price = sqlite3.connect(db_price)

    print("Tables in clean_data.db:", conn_price.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall())
    print("Tables in alpha_os.db:", conn_oi.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall())

    df_p = pd.read_sql_query("SELECT min(ts), max(ts), count(*) FROM ohlc_1h", conn_price)
    print("Price range:", df_p)

    df_o = pd.read_sql_query("SELECT min(ts), max(ts), count(*) FROM open_interest", conn_oi)
    print("OI range:", df_o)

    conn_oi.close()
    conn_price.close()

if __name__ == '__main__':
    main()
