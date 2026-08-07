"""
Update klines from OKX to fill gaps.
Fetches 1H and 4H klines for BTC and stores in DuckDB.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import ccxt, duckdb, time
from datetime import datetime, timedelta, timezone

DB = 'D:/XNLH/data/market_data_server.duckdb'


def create_exchange():
    return ccxt.okx({'enableRateLimit': True})


def fetch_klines(ex, symbol, timeframe, since_ms, limit=200):
    """Fetch klines with pagination."""
    all_candles = []
    current = since_ms
    while True:
        try:
            candles = ex.fetch_ohlcv(symbol, timeframe, since=current, limit=limit)
        except Exception as e:
            print(f'  Error: {e}')
            break
        if not candles:
            break
        all_candles.extend(candles)
        if len(candles) < limit:
            break
        current = candles[-1][0] + 1
        time.sleep(0.2)
    return all_candles


def main():
    con = duckdb.connect(DB)

    # Check current latest
    latest = con.execute("SELECT MAX(ts) FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='1H'").fetchone()[0]
    print(f'Current latest BTC 1H: {latest}')

    # Fetch from 7 days before latest to now
    since = int((latest - timedelta(days=1)).timestamp() * 1000)

    ex = create_exchange()
    ex.load_markets()

    symbols = [
        ('BTC/USDT:USDT', 'BTC-USDT-SWAP'),
        ('ETH/USDT:USDT', 'ETH-USDT-SWAP'),
    ]

    for symbol, inst_id in symbols:
        for tf, bar in [('1h', '1H'), ('4h', '4H')]:
            print(f'Fetching {symbol} {tf}...')
            candles = fetch_klines(ex, symbol, tf, since)
            if not candles:
                print(f'  No new data')
                continue

            rows = []
            for c in candles:
                ts = datetime.fromtimestamp(c[0]/1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
                rows.append((inst_id, bar, ts, c[1], c[2], c[3], c[4], c[5]))

            # Insert
            con.executemany(
                "INSERT OR IGNORE INTO klines (inst_id, bar, ts, open, high, low, close, vol) VALUES (?,?,?,?,?,?,?,?)",
                rows
            )
            con.commit()
            print(f'  Inserted {len(rows)} rows ({rows[0][2][:10]} -> {rows[-1][2][:10]})')

    # Verify
    for inst_id in ['BTC-USDT-SWAP', 'ETH-USDT-SWAP']:
        for bar in ['1H', '4H']:
            r = con.execute(f"SELECT COUNT(*), MAX(ts) FROM klines WHERE inst_id='{inst_id}' AND bar='{bar}'").fetchone()
            print(f'{inst_id} {bar}: {r[0]} rows, latest={r[1]}')

    con.close()
    print('Done.')


if __name__ == '__main__':
    main()
