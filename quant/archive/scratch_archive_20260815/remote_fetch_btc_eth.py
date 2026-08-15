# -*- coding: utf-8 -*-
import ccxt, sqlite3, time
from datetime import datetime, timezone
import pandas as pd

ex = ccxt.binance({'options': {'defaultType': 'future'}})
symbols = [('BTC', 'BTC/USDT:USDT'), ('ETH', 'ETH/USDT:USDT')]

db_path = '/opt/xnlh/data/semiconductor_data.db'
conn = sqlite3.connect(db_path)

for base, sym in symbols:
    print(f"Fetching 1H candles for {base} ({sym})...")
    try:
        ohlcv = ex.fetch_ohlcv(sym, timeframe='1h', limit=1000)
        rows = []
        for c in ohlcv:
            ts_iso = datetime.fromtimestamp(c[0]/1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
            rows.append((ts_iso, base, c[1], c[2], c[3], c[4], c[5]))
        conn.executemany('''
            INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', rows)
        conn.commit()
        print(f"  Saved {len(rows)} candles for {base}.")
    except Exception as e:
        print(f"  Error fetching {base}: {e}")

df = pd.read_sql("SELECT symbol, count(*) as count, min(ts) as min_ts, max(ts) as max_ts FROM ohlcv_1h GROUP BY symbol", conn)
print("\nUpdated DB Summary:\n", df.to_string())
conn.close()
