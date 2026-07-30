import sqlite3
import pandas as pd

def check_startup():
    conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn_log.row_factory = sqlite3.Row

    print("=== PROCESSED SIGNALS TODAY ===")
    p_df = pd.read_sql("SELECT * FROM processed_signals WHERE signal_period LIKE '2026-07-25%'", conn_log)
    print(p_df.to_string())

    print("\n=== SIGNALS TODAY ===")
    s_df = pd.read_sql("SELECT rowid, ts, symbol, direction, score FROM signals WHERE ts LIKE '2026-07-25%'", conn_log)
    print(s_df.to_string())

    print("\n=== ORDERS TODAY ===")
    o_df = pd.read_sql("SELECT rowid, ts, symbol, direction, quantity, filled_price FROM orders WHERE ts LIKE '2026-07-25%'", conn_log)
    print(o_df.to_string())

    conn_log.close()

if __name__ == '__main__':
    check_startup()
