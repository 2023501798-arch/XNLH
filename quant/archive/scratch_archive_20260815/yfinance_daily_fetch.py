"""Try yfinance for SNDK/MU daily data (real US stock, no token liquidity issue)."""
import sys, os
sys.stdout.reconfigure(encoding='utf-8')
import platformdirs
platformdirs.user_cache_dir = lambda *a, **k: r'd:\XNLH\tmp_cache'

import yfinance as yf
import sqlite3

PROXY = 'http://127.0.0.1:10808'
os.environ['HTTP_PROXY'] = PROXY
os.environ['HTTPS_PROXY'] = PROXY

DB = r'd:/XNLH/data/us_stocks.db'
conn = sqlite3.connect(DB)
conn.execute('''CREATE TABLE IF NOT EXISTS ohlcv_1d (
    ts TEXT NOT NULL, symbol TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (ts, symbol))''')

for sym in ['SNDK', 'MU']:
    try:
        df = yf.download(sym, start='2026-04-01', end='2026-08-15',
                         interval='1d', progress=False, auto_adjust=True)
        if df.empty:
            print(f'{sym}: empty')
            continue
        df = df.reset_index()
        rows = []
        for _, r in df.iterrows():
            ts = str(r['Date'])[:10] + ' 00:00:00'
            rows.append((ts, sym, float(r['Open']), float(r['High']),
                         float(r['Low']), float(r['Close']), float(r['Volume'])))
        conn.executemany('INSERT OR REPLACE INTO ohlcv_1d VALUES (?,?,?,?,?,?,?)', rows)
        conn.commit()
        print(f'{sym}: {len(rows)} daily bars | {rows[0][0][:10]} .. {rows[-1][0][:10]}')
        print(f'  price: {rows[0][4]:.2f} -> {rows[-1][4]:.2f}')
    except Exception as e:
        print(f'{sym}: {type(e).__name__}: {e}')

conn.close()
print('DONE')
