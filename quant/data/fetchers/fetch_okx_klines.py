"""Fetch OKX K-line data for all symbols in current universe"""
import requests, sqlite3, pandas as pd, time, sys, os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from trading.strategy_config import UNIVERSE

PROXY = {'http': 'http://127.0.0.1:10808', 'https': 'http://127.0.0.1:10808'}
DB_PATH = 'D:/XNLH/data/okx_klines.db'
START = '2025-12-01'

def fetch(inst_id, bar='1H'):
    url = 'https://www.okx.com/api/v5/market/history-candles'
    all_data = []
    after = ''
    start_ts = int(pd.Timestamp(START).timestamp() * 1000)
    for _ in range(200):
        params = {'instId': inst_id, 'bar': bar, 'limit': 100}
        if after: params['after'] = after
        try:
            resp = requests.get(url, params=params, timeout=30, proxies=PROXY)
            if resp.status_code != 200: break
            data = resp.json().get('data', [])
            if not data: break
        except: break
        all_data.extend(data)
        after = data[-1][0]
        if int(data[-1][0]) < start_ts: break
        if len(data) < 100: break
        time.sleep(0.2)
    records = []
    for d in all_data:
        ts_ms = int(d[0])
        if ts_ms >= start_ts:
            ts = pd.to_datetime(ts_ms, unit='ms').isoformat()
            records.append((ts, float(d[1]), float(d[2]), float(d[3]), float(d[4]), float(d[5])))
    return records

db = sqlite3.connect(DB_PATH)
for name in UNIVERSE:
    inst = f'{name}-USDT-SWAP'
    print(f'{name}: fetching...', flush=True)
    records = fetch(inst)
    if records:
        for r in records:
            db.execute('INSERT OR IGNORE INTO klines_1h VALUES (?,?,?,?,?,?,?)', (r[0], f'{name}-USDT-SWAP', r[1], r[2], r[3], r[4], r[5]))
        db.commit()
        print(f'  {name}: {len(records)} rows', flush=True)
    time.sleep(0.5)

cur = db.cursor()
cur.execute('SELECT symbol, COUNT(*) FROM klines_1h GROUP BY symbol')
for r in cur.fetchall(): print(f'{r[0]}: {r[1]}')
db.close()
print('Done.', flush=True)
