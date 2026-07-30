import sqlite3
import pandas as pd

def inspect_double():
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    print("=== LAST 6 TRADES IN DB ===")
    df = pd.read_sql('SELECT trade_id, symbol, direction, entry_price, exit_price, pnl, ts, signal_period, reason FROM trades ORDER BY rowid DESC LIMIT 6', conn)
    print(df)
    conn.close()

if __name__ == '__main__':
    inspect_double()
