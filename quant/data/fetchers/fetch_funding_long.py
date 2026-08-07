"""Fetch long history funding rate from OKX."""
import ccxt, sqlite3, time
from datetime import datetime, timedelta

exchange = ccxt.okx({'enableRateLimit': True})
exchange.load_markets()

con = sqlite3.connect('/opt/xnlh/data/funding_long.db')
con.execute('CREATE TABLE IF NOT EXISTS funding_rate (inst_id TEXT, ts TEXT, rate REAL, PRIMARY KEY (inst_id, ts))')

SYMBOLS = ['BTC/USDT:USDT', 'ETH/USDT:USDT', 'SOL/USDT:USDT']

for sym in SYMBOLS:
    inst_id = sym.replace('/', '-').replace(':USDT', '-SWAP')
    print(f'Fetching {inst_id}...', flush=True)

    all_data = []
    start = datetime(2023, 1, 1)
    end = datetime.now()
    current = start

    while current < end:
        since = int(current.timestamp() * 1000)
        batch_count = 0

        while True:
            try:
                data = exchange.fetch_funding_rate_history(sym, since=since, limit=100)
            except Exception as e:
                print(f'  Error at {current}: {e}', flush=True)
                break
            if not data:
                break
            all_data.extend(data)
            batch_count += len(data)
            since = data[-1]['timestamp'] + 1
            if len(data) < 100:
                break
            time.sleep(0.2)

        current += timedelta(days=90)
        if batch_count > 0:
            print(f'  batch: {batch_count} rows', flush=True)

    for d in all_data:
        ts = datetime.fromtimestamp(d['timestamp'] / 1000).isoformat()
        rate = d.get('fundingRate', 0)
        if rate is not None:
            con.execute('INSERT OR REPLACE INTO funding_rate VALUES (?,?,?)', [inst_id, ts, rate])
    print(f'  Total: {len(all_data)} rows', flush=True)

con.commit()
con.close()
print('Done')
