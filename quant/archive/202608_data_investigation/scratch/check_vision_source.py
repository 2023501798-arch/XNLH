import requests, io, zipfile, csv, sqlite3
import pandas as pd

# Let's download 1 day of FUTURES klines and 1 day of SPOT klines from data.binance.vision for 2023-01-01
BASE = 'https://data.binance.vision'

def get_day(is_futures, symbol, ds):
    prefix = 'futures/um' if is_futures else 'spot'
    url = f'{BASE}/data/{prefix}/daily/klines/{symbol}/1h/{symbol}-1h-{ds}.zip'
    try:
        r = requests.get(url, timeout=15)
        if r.status_code != 200:
            return None
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        with zf.open(zf.namelist()[0]) as f:
            rows = list(csv.reader(io.TextIOWrapper(f, encoding='utf-8')))
            # filter header
            rows = [row for row in rows if row[0].isdigit()]
            return rows
    except Exception as e:
        print(f"Error fetching {url}: {e}")
        return None

fut_rows = get_day(True, 'BTCUSDT', '2023-01-01')
spot_rows = get_day(False, 'BTCUSDT', '2023-01-01')

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
db_rows = conn.execute("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='BTC' AND ts LIKE '2023-01-01%' ORDER BY ts").fetchall()
conn.close()

print(f"Fetched 2023-01-01: Futures={len(fut_rows) if fut_rows else 0} rows, Spot={len(spot_rows) if spot_rows else 0} rows, DB={len(db_rows)} rows")

if fut_rows and spot_rows and db_rows:
    print(f"\nComparing 2023-01-01 00:00:")
    print(f"  DB:      O={db_rows[0][1]} C={db_rows[0][4]} V={db_rows[0][5]}")
    print(f"  Futures: O={fut_rows[0][1]} C={fut_rows[0][4]} V={fut_rows[0][5]}")
    print(f"  Spot:    O={spot_rows[0][1]} C={spot_rows[0][4]} V={spot_rows[0][5]}")
    
    # Check match
    db_c = float(db_rows[0][4])
    f_c = float(fut_rows[0][4])
    s_c = float(spot_rows[0][4])
    
    if abs(db_c - f_c) < abs(db_c - s_c):
        print("\n>>> Local DB 2023-01-01 is closer to / matches FUTURES data <<<")
    else:
        print("\n>>> Local DB 2023-01-01 is closer to / matches SPOT data <<<")
