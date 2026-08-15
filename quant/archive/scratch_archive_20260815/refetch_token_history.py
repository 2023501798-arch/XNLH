"""Refetch SNDK/MU/BTC token history at max depth (1500 x 1H) for out-of-time exam."""
import sys, sqlite3
sys.stdout.reconfigure(encoding='utf-8')
import ccxt
from datetime import datetime, timezone

PROXY = 'http://127.0.0.1:10808'
ex = ccxt.binance({
    'options': {'defaultType': 'future'},
    'proxies': {'http': PROXY, 'https': PROXY},
    'timeout': 30000,
})
ex.load_markets()

DB = r'd:/XNLH/data/semiconductor_data.db'
conn = sqlite3.connect(DB)
conn.execute('''CREATE TABLE IF NOT EXISTS ohlcv_1h (
    ts TEXT NOT NULL, symbol TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (ts, symbol))''')

for base in ['SNDK', 'MU']:
    sym = f'{base}/USDT:USDT'
    all_rows = []
    earliest = None
    for page in range(6):
        params = {'limit': 1000}
        if earliest is not None:
            params['endTime'] = earliest - 1
        ohlcv = ex.fetch_ohlcv(sym, timeframe='1h', params={**params} if earliest is None else params)
        if not ohlcv:
            break
        for c in ohlcv:
            ts = datetime.fromtimestamp(c[0] / 1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
            all_rows.append((ts, base, c[1], c[2], c[3], c[4], c[5]))
        earliest = ohlcv[0][0]
        print(f'{base} page{page+1}: +{len(ohlcv)} bars, earliest now {all_rows[-1][0] if page == 0 else ""}', flush=True)
        if len(ohlcv) < 2:
            break
    conn.executemany('INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', all_rows)
    conn.commit()
    uniq = sorted(set(r[0] for r in all_rows))
    print(f'{base}: {len(uniq)} unique bars | {uniq[0]} .. {uniq[-1]}')
conn.close()
print('DONE')
