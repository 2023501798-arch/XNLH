# -*- coding: utf-8 -*-
import yfinance as yf
import sqlite3, json

DB = '/tmp/us_stocks_daily.db'
conn = sqlite3.connect(DB)
conn.execute('''CREATE TABLE IF NOT EXISTS ohlcv_1d (
    ts TEXT NOT NULL, symbol TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (ts, symbol))''')

for sym in ['SNDK', 'MU']:
    try:
        df = yf.download(sym, start='2026-01-01', end='2026-08-15',
                         interval='1d', progress=False, auto_adjust=True)
        if df.empty:
            print(f'{sym}: empty', flush=True)
            continue
        df = df.reset_index()
        rows = []
        for _, r in df.iterrows():
            ts = str(r['Date'])[:10] + ' 00:00:00'
            rows.append((ts, sym, float(r['Open']), float(r['High']),
                         float(r['Low']), float(r['Close']), float(r['Volume'])))
        conn.executemany('INSERT OR REPLACE INTO ohlcv_1d VALUES (?,?,?,?,?,?,?)', rows)
        conn.commit()
        print(f'{sym}: {len(rows)} daily bars | {rows[0][0][:10]} .. {rows[-1][0][:10]}', flush=True)
        print(f'  price: {rows[0][4]:.2f} -> {rows[-1][4]:.2f}', flush=True)
    except Exception as e:
        print(f'{sym}: {type(e).__name__}: {e}', flush=True)

conn.close()
print('DONE', flush=True)
