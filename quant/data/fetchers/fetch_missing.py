"""
Fetch missing coin data from OKX.
Run on server where OKX API is accessible.
"""
import ccxt, csv, time, sys

exchange = ccxt.okx({'enableRateLimit': True})
exchange.load_markets()

MISSING = {
    'HYPE-USDT-SWAP': 'HYPE/USDT:USDT',
    'ZEC-USDT-SWAP': 'ZEC/USDT:USDT',
    'MU-USDT-SWAP': 'MU/USDT:USDT',
    'SKHYNIX-USDT-SWAP': 'SKHYNIX/USDT:USDT',
    'SNDK-USDT-SWAP': 'SNDK/USDT:USDT',
    'SOXL-USDT-SWAP': 'SOXL/USDT:USDT',
    'SPCX-USDT-SWAP': 'SPCX/USDT:USDT',
}

for inst_id, okx_sym in MISSING.items():
    if okx_sym not in exchange.markets:
        print(f'SKIP {inst_id}: not on OKX', flush=True)
        continue

    print(f'Fetching {inst_id} ({okx_sym})...', flush=True)
    all_data = []
    since = exchange.parse8601('2024-01-01T00:00:00Z')

    while True:
        try:
            ohlcv = exchange.fetch_ohlcv(okx_sym, '1h', since=since, limit=300)
        except Exception as e:
            print(f'  Error: {e}', flush=True)
            time.sleep(5)
            continue
        if not ohlcv:
            break
        all_data.extend(ohlcv)
        since = ohlcv[-1][0] + 1
        if len(ohlcv) < 300:
            break
        time.sleep(0.3)

    if all_data:
        path = f'/tmp/{inst_id}.csv'
        with open(path, 'w', newline='') as f:
            writer = csv.writer(f)
            for row in all_data:
                writer.writerow(row)
        print(f'  OK: {len(all_data)} rows -> {path}', flush=True)
    else:
        print(f'  No data', flush=True)

print('Done', flush=True)
