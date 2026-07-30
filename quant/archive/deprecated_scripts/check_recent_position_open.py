import sqlite3
import pandas as pd

def check_recent():
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')

    print("=== RECENT TRADES ===")
    try:
        df_trades = pd.read_sql('SELECT * FROM trades ORDER BY rowid DESC LIMIT 5', conn)
        print(df_trades)
    except Exception as e:
        print(e)

    print("\n=== RECENT SIGNALS ===")
    try:
        df_signals = pd.read_sql('SELECT * FROM signals ORDER BY rowid DESC LIMIT 10', conn)
        print(df_signals)
    except Exception as e:
        print(e)

    print("\n=== RECENT PROCESSED SIGNALS ===")
    try:
        df_proc = pd.read_sql('SELECT * FROM processed_signals ORDER BY rowid DESC LIMIT 10', conn)
        print(df_proc)
    except Exception as e:
        print(e)

    conn.close()

if __name__ == '__main__':
    check_recent()
