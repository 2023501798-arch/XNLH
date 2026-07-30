import sqlite3, os
import pandas as pd
import numpy as np

def main():
    print("=" * 85)
    print("      DEEP DIVE: JULY 23 08:00 BEIJING (00:00 UTC) ZEC SIGNAL & LOG AUDIT      ")
    print("=" * 85)

    log_db = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'quant/trading/trading_log.db'
    conn = sqlite3.connect(log_db)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    print("\n1. Recent Signals in DB (Last 15):")
    sigs = cur.execute("SELECT rowid, * FROM signals ORDER BY rowid DESC LIMIT 15").fetchall()
    for s in sigs:
        print(dict(s))

    print("\n2. Processed Signals in DB (Last 15):")
    ps = cur.execute("SELECT rowid, * FROM processed_signals ORDER BY rowid DESC LIMIT 15").fetchall()
    for p in ps:
        print(dict(p))

    print("\n3. Recent Event Log for ZEC (Last 15):")
    evs = cur.execute("SELECT rowid, * FROM event_log WHERE symbol='ZEC' ORDER BY rowid DESC LIMIT 15").fetchall()
    for e in evs:
        print(dict(e))

    print("\n4. Active Positions in DB:")
    pos = cur.execute("SELECT rowid, * FROM positions").fetchall()
    for p in pos:
        print(dict(p))

    conn.close()

if __name__ == '__main__':
    main()
