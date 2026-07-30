import sqlite3
import json

def main():
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn.row_factory = sqlite3.Row

    print("=================== BTC RECENT SIGNALS ===================")
    signals = conn.execute("SELECT * FROM signals WHERE symbol='BTC' ORDER BY rowid DESC LIMIT 5").fetchall()
    for s in signals:
        print(dict(s))

    print("\n=================== BTC PROCESSED SIGNALS ===================")
    proc = conn.execute("SELECT * FROM processed_signals WHERE symbol='BTC' ORDER BY rowid DESC LIMIT 5").fetchall()
    for p in proc:
        print(dict(p))

    print("\n=================== BTC RECENT TRADES ===================")
    trades = conn.execute("SELECT * FROM trades WHERE symbol='BTC' ORDER BY rowid DESC LIMIT 5").fetchall()
    for t in trades:
        print(dict(t))

    print("\n=================== BTC RECENT EVENT LOG ===================")
    events = conn.execute("SELECT * FROM event_log WHERE symbol='BTC' ORDER BY rowid DESC LIMIT 10").fetchall()
    for e in events:
        print(dict(e))

if __name__ == '__main__':
    main()
