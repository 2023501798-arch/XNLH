"""
Fetch 6-month 1H klines from OKX — Server version (SQLite).
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import ccxt, sqlite3, time
from datetime import datetime, timedelta, timezone

DB_PATH = '/opt/xnlh/data/altcoins.db'

COINS = [
    'PEPE/USDT:USDT', 'SHIB/USDT:USDT', 'DOGE/USDT:USDT',
    'ADA/USDT:USDT', 'XRP/USDT:USDT', 'ARB/USDT:USDT',
    'SUI/USDT:USDT', 'WIF/USDT:USDT', 'OP/USDT:USDT',
    'TRX/USDT:USDT', 'NEAR/USDT:USDT', 'DOT/USDT:USDT',
    'APT/USDT:USDT', 'UNI/USDT:USDT', 'SOL/USDT:USDT',
    'BTC/USDT:USDT', 'ETH/USDT:USDT', 'AAVE/USDT:USDT',
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS klines (
    inst_id TEXT NOT NULL,
    bar TEXT NOT NULL,
    ts TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, vol REAL,
    PRIMARY KEY (inst_id, bar, ts)
);
CREATE INDEX IF NOT EXISTS idx_kl_ts ON klines(ts);
CREATE INDEX IF NOT EXISTS idx_kl_inst ON klines(inst_id, bar);
"""

def create_exchange():
    return ccxt.okx({'enableRateLimit': True})

def fetch_ohlcv_paginated(ex, symbol, since_ms, timeframe='1h', limit=100):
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
        if len(candles) < limit:
            break
        current_since = candles[-1][0] + 1
        time.sleep(0.15)
    return all_candles

def main():
    since = datetime.now(timezone.utc) - timedelta(days=180)
    since_ms = int(since.timestamp() * 1000)
    print(f'Fetching from: {since.strftime("%Y-%m-%d")}')

    ex = create_exchange()
    ex.load_markets()

    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)

    for symbol in COINS:
        inst_id = symbol.replace('/', '-').replace(':', '-')

        existing = conn.execute(
            "SELECT COUNT(*) FROM klines WHERE inst_id=? AND bar='1H'", (inst_id,)
        ).fetchone()[0]

        if existing > 3000:
            print(f'{symbol}: {existing} bars, skip')
            continue

        print(f'{symbol}: fetching...', end=' ')
        candles = fetch_ohlcv_paginated(ex, symbol, since_ms)

        if not candles:
            print('no data')
            continue

        rows = []
        for c in candles:
            ts = datetime.utcfromtimestamp(c[0] / 1000).strftime('%Y-%m-%d %H:%M:%S')
            rows.append((inst_id, '1H', ts, c[1], c[2], c[3], c[4], c[5]))

        conn.executemany(
            "INSERT OR IGNORE INTO klines (inst_id, bar, ts, open, high, low, close, vol) VALUES (?,?,?,?,?,?,?,?)",
            rows
        )
        conn.commit()
        print(f'{len(rows)} bars ({rows[0][2][:10]} -> {rows[-1][2][:10]})')
        time.sleep(0.3)

    print('\n=== Summary ===')
    for r in conn.execute("""
        SELECT inst_id, COUNT(*), MIN(ts), MAX(ts)
        FROM klines WHERE bar='1H'
        GROUP BY inst_id HAVING COUNT(*) > 100
        ORDER BY COUNT(*) DESC
    """).fetchall():
        print(f'  {r[0]:<25} {r[1]:>6} bars  {r[2][:10]} -> {r[3][:10]}')

    conn.close()
    print('\nDone.')

if __name__ == '__main__':
    main()
