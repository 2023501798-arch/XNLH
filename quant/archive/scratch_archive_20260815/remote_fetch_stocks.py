import sqlite3, time
import yfinance as yf

SYMS = ['SNDK', 'MU', 'NVDA', 'SOXL']
db = '/opt/xnlh/data/us_stocks.db'
conn = sqlite3.connect(db)
conn.execute('''CREATE TABLE IF NOT EXISTS ohlcv_1h (
    ts TEXT NOT NULL, symbol TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (ts, symbol))''')


def fetch(sym, attempts=4):
    for i in range(attempts):
        try:
            return yf.Ticker(sym).history(period='6mo', interval='1h')
        except Exception as e:
            wait = 75 * (i + 1)
            print(f'{sym} attempt {i+1} failed ({type(e).__name__}), sleep {wait}s', flush=True)
            time.sleep(wait)
    return None


for s in SYMS:
    h = fetch(s)
    if h is None or h.empty:
        print(s, 'FAILED_ALL_ATTEMPTS', flush=True)
        continue
    h = h.reset_index()
    rows = []
    for _, r in h.iterrows():
        ts = r['Datetime'].tz_convert('UTC').strftime('%Y-%m-%d %H:%M:%S')
        rows.append((ts, s, float(r['Open']), float(r['High']),
                     float(r['Low']), float(r['Close']), float(r['Volume'])))
    conn.executemany('INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', rows)
    conn.commit()
    print(s, len(rows), 'bars', rows[0][0], '..', rows[-1][0], flush=True)

conn.close()
print('DONE', flush=True)
