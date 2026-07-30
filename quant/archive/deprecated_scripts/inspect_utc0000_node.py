"""
Inspect UTC 00:00 Node Signal & Trade Execution for BTC
======================================================
Queries trading_log.db and alpha_os.db specifically at the UTC 00:00 (8:00 AM CST) node.
"""
import sqlite3
import pandas as pd
import numpy as np

def main():
    conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn_log.row_factory = sqlite3.Row

    print("=================== SIGNALS LOGGED AROUND UTC 00:00 (8:00 AM CST) ===================")
    signals = conn_log.execute(
        "SELECT * FROM signals WHERE ts >= '2026-07-25T00:00:00' OR ts >= '2026-07-25 00:00:00' ORDER BY rowid"
    ).fetchall()
    for s in signals:
        print(dict(s))

    print("\n=================== PROCESSED SIGNALS FOR UTC 00:00 ===================")
    proc = conn_log.execute(
        "SELECT * FROM processed_signals WHERE signal_period LIKE '%2026-07-25-00%' OR created_at >= '2026-07-25 00:00:00' ORDER BY rowid"
    ).fetchall()
    for p in proc:
        print(dict(p))

    print("\n=================== EVENTS AROUND UTC 00:00 ===================")
    events = conn_log.execute(
        "SELECT event_type, trade_id, symbol, data, created_at FROM event_log WHERE created_at >= '2026-07-25 00:00:00' ORDER BY rowid LIMIT 20"
    ).fetchall()
    for e in events:
        print(dict(e))

    conn_log.close()

if __name__ == '__main__':
    main()
