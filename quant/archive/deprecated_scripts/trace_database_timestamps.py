import sqlite3
import pandas as pd

def trace_data():
    conn_os = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
    conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn_log.row_factory = sqlite3.Row

    print("=== 1. ZEC OPEN_INTEREST 在 07-24 至 07-25 的真实入库数据 ===")
    oi_df = pd.read_sql('''
        SELECT ts, oi_value 
        FROM open_interest 
        WHERE symbol='ZEC' AND ts >= '2026-07-24 00:00:00' 
        ORDER BY ts ASC
    ''', conn_os)
    print(oi_df.to_string())

    print("\n=== 2. TRADING_LOG.DB 中 SIGNALS 表在 07-24 至 07-25 的全部记录 ===")
    sig_df = pd.read_sql('''
        SELECT rowid, ts, symbol, direction, score 
        FROM signals 
        WHERE ts >= '2026-07-24 00:00:00' 
        ORDER BY rowid ASC
    ''', conn_log)
    print(sig_df.to_string())

    conn_os.close()
    conn_log.close()

if __name__ == '__main__':
    trace_data()
