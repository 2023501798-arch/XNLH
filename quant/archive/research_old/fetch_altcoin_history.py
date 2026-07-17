"""
Fetch 6-month 1H klines from OKX for altcoins.
Paginated fetching, stores to DuckDB.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
import ccxt, duckdb, time
from datetime import datetime, timedelta

DB = 'D:/XNLH/data/market_data_server.duckdb'

COINS = [
    'PEPE-USDT-SWAP', 'SHIB-USDT-SWAP', 'DOGE-USDT-SWAP',
    'ADA-USDT-SWAP', 'XRP-USDT-SWAP', 'ARB-USDT-SWAP',
    'SUI-USDT-SWAP', 'WIF-USDT-SWAP', 'OP-USDT-SWAP',
    'TRX-USDT-SWAP', 'NEAR-USDT-SWAP', 'DOT-USDT-SWAP',
    'APT-USDT-SWAP', 'UNI-USDT-SWAP', 'SOL-USDT-SWAP',
    'BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'AAVE-USDT-SWAP',
]

def create_exchange():
    return ccxt.okx({'enableRateLimit': True})

def fetch_ohlcv_paginated(ex, symbol, since_ms, timeframe='1h', limit=100):
    """Fetch OHLCV with pagination."""
    all_candles = []
    current_since = since_ms

    while True:
        try:
            candles = ex.fetch_ohlcv(symbol, timeframe, since=current_since, limit=limit)
        except Exception as e:
            print(f'    Error: {e}')
            break

        if not candles:
            break

        all_candles.extend(candles)
        last_ts = candles[-1][0]

        # Move forward
        if len(candles) < limit:
            break
        current_since = last_ts + 1
        time.sleep(0.2)

    return all_candles

def main():
    # 6 months back
    since = datetime.utcnow() - timedelta(days=180)
    since_ms = int(since.timestamp() * 1000)
    print(f'Fetching from: {since.strftime("%Y-%m-%d")}')

    ex = create_exchange()
    ex.load_markets()

    con = duckdb.connect(DB)
    con.execute("""
        CREATE TABLE IF NOT EXISTS klines (
            inst_id VARCHAR,
            bar VARCHAR,
            ts TIMESTAMP,
            open DOUBLE,
            high DOUBLE,
            low DOUBLE,
            close DOUBLE,
            vol DOUBLE
        )
    """)

    for symbol in COINS:
        inst_id = symbol.replace('/', '-').replace(':','-')  # Already in correct format

        # Check existing data
        existing = con.execute(f"""
            SELECT COUNT(*) FROM klines
            WHERE inst_id = '{inst_id}' AND bar = '1H'
        """).fetchone()[0]

        if existing > 3000:
            print(f'{symbol}: {existing} bars already, skipping')
            continue

        print(f'{symbol}: fetching...', end=' ')
        candles = fetch_ohlcv_paginated(ex, symbol, since_ms)

        if not candles:
            print('no data')
            continue

        # Deduplicate
        rows = []
        for c in candles:
            ts = datetime.utcfromtimestamp(c[0] / 1000)
            rows.append((inst_id, '1H', ts, c[1], c[2], c[3], c[4], c[5]))

        # Insert
        con.executemany("""
            INSERT INTO klines (inst_id, bar, ts, open, high, low, close, vol)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, rows)

        print(f'{len(rows)} bars ({rows[0][2].strftime("%Y-%m-%d")} -> {rows[-1][2].strftime("%Y-%m-%d")})')
        time.sleep(0.5)

    # Summary
    print('\n=== Summary ===')
    for r in con.execute("""
        SELECT inst_id, COUNT(*) as bars, MIN(ts), MAX(ts)
        FROM klines WHERE bar = '1H'
        GROUP BY inst_id HAVING bars > 100
        ORDER BY bars DESC
    """).fetchall():
        print(f'  {r[0]:<25} {r[1]:>6} bars  {str(r[2])[:10]} -> {str(r[3])[:10]}')

    con.close()
    print('\nDone.')

if __name__ == '__main__':
    main()
