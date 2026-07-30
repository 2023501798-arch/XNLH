import sqlite3
import json

def main():
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn.row_factory = sqlite3.Row

    print("=================== ALL SIGNALS CREATED SINCE 2026-07-25 00:00 ===================")
    signals = conn.execute("SELECT * FROM signals WHERE ts >= '2026-07-25' ORDER BY rowid DESC").fetchall()
    for s in signals:
        print(dict(s))

    print("\n=================== ALL PROCESSED SIGNALS SINCE 2026-07-25 00:00 ===================")
    proc = conn.execute("SELECT * FROM processed_signals WHERE created_at >= '2026-07-25' ORDER BY rowid DESC").fetchall()
    for p in proc:
        print(dict(p))

if __name__ == '__main__':
    main()
