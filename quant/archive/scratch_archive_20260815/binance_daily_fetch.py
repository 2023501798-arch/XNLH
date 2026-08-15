"""Fetch SNDK/MU daily bars from Binance — daily may go deeper than 1H."""
import sys, os, sqlite3
sys.stdout.reconfigure(encoding='utf-8')
from datetime import datetime, timezone
import ccxt

PROXY = 'http://127.0.0.1:10808'
ex = ccxt.binance({'options': {'defaultType': 'future'},
                   'proxies': {'http': PROXY, 'https': PROXY}, 'timeout': 30000})
ex.load_markets()

DB = r'd:/XNLH/data/semiconductor_data.db'
conn = sqlite3.connect(DB)
conn.execute('''CREATE TABLE IF NOT EXISTS ohlcv_1d (
    ts TEXT NOT NULL, symbol TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (ts, symbol))''')

for base in ['SNDK', 'MU', 'NVDA', 'SOXL']:
    sym = f'{base}/USDT:USDT'
    if sym not in ex.markets:
        print(f'{base}: not listed')
        continue
    all_rows = []
    earliest = None
    for page in range(10):
        params = {'limit': 1000}
        if earliest:
            params['endTime'] = earliest - 1
        ohlcv = ex.fetch_ohlcv(sym, timeframe='1d', params=params)
        if not ohlcv:
            break
        for c in ohlcv:
            ts = datetime.fromtimestamp(c[0]/1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
            all_rows.append((ts, base, c[1], c[2], c[3], c[4], c[5]))
        earliest = ohlcv[0][0]
        if len(ohlcv) < 2:
            break
    conn.executemany('INSERT OR REPLACE INTO ohlcv_1d VALUES (?,?,?,?,?,?,?)', all_rows)
    conn.commit()
    uniq = sorted(set(r[0] for r in all_rows))
    print(f'{base}: {len(uniq)} daily bars | {uniq[0][:10]} .. {uniq[-1][:10]}')

conn.close()
print('DONE')
