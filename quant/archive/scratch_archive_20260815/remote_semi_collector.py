# -*- coding: utf-8 -*-
import ccxt, sqlite3, time, os
from datetime import datetime, timezone
import pandas as pd

ex = ccxt.binance({'options': {'defaultType': 'future'}})
markets = ex.load_markets()

# Check all possible variations of SNDK, MU, SOXL, NVDA
target_bases = ['SNDK', 'MU', 'SOXL', 'NVDA']
matched_symbols = []
for m_id, m in markets.items():
    if m.get('base') in target_bases and m.get('quote') == 'USDT':
        matched_symbols.append((m['base'], m['symbol']))

print(f"Matched Target Markets on Binance Futures: {matched_symbols}")

db_path = '/opt/xnlh/data/semiconductor_data.db'
conn = sqlite3.connect(db_path)
conn.execute('''
    CREATE TABLE IF NOT EXISTS ohlcv_1h (
        ts TEXT NOT NULL,
        symbol TEXT NOT NULL,
        open REAL,
        high REAL,
        low REAL,
        close REAL,
        volume REAL,
        PRIMARY KEY (ts, symbol)
    )
''')
conn.commit()

for base, sym in matched_symbols:
    print(f"Fetching 1H candles for {base} ({sym})...")
    try:
        # Fetch 1500 1H candles
        ohlcv = ex.fetch_ohlcv(sym, timeframe='1h', limit=1500)
        print(f"  Got {len(ohlcv)} candles for {base}.")
        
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

print("\n=== Summary of Ingested Semiconductor Data ===")
df = pd.read_sql("SELECT symbol, count(*) as total_candles, min(ts) as start_time_utc, max(ts) as end_time_utc FROM ohlcv_1h GROUP BY symbol", conn)
print(df.to_string())
conn.close()
