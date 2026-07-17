import ccxt
import sqlite3
import time
from datetime import datetime, timedelta

DB_PATH = "D:/XNLH/data/clean_data.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS ohlc_1h (
        ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL,
        source TEXT DEFAULT 'okx',
        PRIMARY KEY (ts, symbol))""")
    conn.commit()
    return conn

def fetch_klines(exchange, symbol, since_ms, until_ms):
    all_klines = []
    current = since_ms
    while current < until_ms:
        try:
            klines = exchange.fetch_ohlcv(symbol, "1h", since=current, limit=1000)
            if not klines:
                break
            all_klines.extend(klines)
            current = klines[-1][0] + 3600000
            ts = datetime.fromtimestamp(klines[-1][0]/1000)
            print("  Fetched " + str(len(all_klines)) + " klines, latest: " + str(ts))
            time.sleep(0.5)
        except Exception as e:
            print("  Error: " + str(e))
            time.sleep(5)
    return all_klines

def main():
    exchange = ccxt.binance({"enableRateLimit": True, "options": {"defaultType": "future"}})
    conn = init_db()
    fetches = [
        ("BTC/USDT:USDT", "BTC-BINANCE", datetime(2022, 1, 1)),
        ("ZEC/USDT:USDT", "ZEC-BINANCE", datetime(2023, 4, 14)),
        ("HYPE/USDT:USDT", "HYPE-BINANCE", datetime(2025, 5, 30)),
    ]
    until_ms = int(datetime.now().timestamp() * 1000)
    for binance_sym, db_sym, start_date in fetches:
        print("\n=== " + db_sym + " from " + start_date.strftime("%Y-%m-%d") + " ===")
        since_ms = int(start_date.timestamp() * 1000)
        row = conn.execute("SELECT MAX(ts) FROM ohlc_1h WHERE symbol=?", (db_sym,)).fetchone()
        if row[0]:
            print("  Existing data up to: " + str(row[0]))
            last_ts = datetime.fromisoformat(row[0])
            since_ms = int((last_ts + timedelta(hours=1)).timestamp() * 1000)
        klines = fetch_klines(exchange, binance_sym, since_ms, until_ms)
        count = 0
        for k in klines:
            ts = datetime.fromtimestamp(k[0]/1000).isoformat()
            try:
                conn.execute("INSERT OR IGNORE INTO ohlc_1h (ts,symbol,open,high,low,close,volume,source) VALUES (?,?,?,?,?,?,?,?)",
                    (ts, db_sym, k[1], k[2], k[3], k[4], k[5], "binance"))
                count += 1
            except:
                pass
        conn.commit()
        print("  Inserted " + str(count) + " new rows")
    print("\n=== Final Data Range ===")
    for _, db_sym, _ in fetches:
        row = conn.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlc_1h WHERE symbol=?", (db_sym,)).fetchone()
        print(db_sym + ": " + str(row[0]) + " rows, " + str(row[1]) + " -> " + str(row[2]))
    conn.close()

if __name__ == "__main__":
    main()
