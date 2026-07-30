import sqlite3
import pandas as pd

def inspect_all():
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    print("=== ALL TRADES IN DB ===")
    df = pd.read_sql('SELECT rowid, trade_id, symbol, direction, entry_price, exit_price, pnl, pnl_pct, reason, ts, signal_period FROM trades ORDER BY rowid ASC', conn)
    print(df.to_string())
    conn.close()

if __name__ == '__main__':
    inspect_all()
