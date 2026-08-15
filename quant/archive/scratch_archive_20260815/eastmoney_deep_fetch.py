"""Try fetching deeper SNDK/MU history from EastMoney (real US stock data)."""
import sys, sqlite3, time, json, os
from datetime import datetime, timedelta
import requests
sys.stdout.reconfigure(encoding='utf-8')

S = requests.Session()
S.headers.update({'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0',
                  'Referer': 'https://quote.eastmoney.com/'})
S.trust_env = False  # bypass proxy for domestic API

DB = r'd:/XNLH/data/us_stocks.db'
conn = sqlite3.connect(DB)
conn.execute('''CREATE TABLE IF NOT EXISTS ohlcv_1h (
    ts TEXT NOT NULL, symbol TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (ts, symbol))''')

for name, secid in [('SNDK', '105.SNDK'), ('MU', '105.MU')]:
    for lmt in [500, 1000, 2000]:
        url = (f'https://push2his.eastmoney.com/api/qt/stock/kline/get'
               f'?secid={secid}&klt=60&fqt=1&lmt={lmt}&end=20500101'
               f'&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58')
        try:
            r = S.get(url, timeout=25)
            kl = (r.json().get('data') or {}).get('klines') or []
            print(f'{name} lmt={lmt}: got {len(kl)} bars', flush=True)
            if len(kl) > 0:
                first = kl[0].split(',')[0]
                last = kl[-1].split(',')[0]
                print(f'  range: {first} .. {last}', flush=True)
                if len(kl) > 140:
                    break
        except Exception as e:
            print(f'{name} lmt={lmt}: {type(e).__name__}: {e}', flush=True)
        time.sleep(2)

    # Save whatever we got with the best lmt
    if kl:
        rows = []
        for line in kl:
            p = line.split(',')
            bj_str = p[0]
            try:
                bj = datetime.strptime(bj_str, '%Y-%m-%d %H:%M')
                utc = (bj - timedelta(hours=8)).strftime('%Y-%m-%d %H:%M:%S')
                rows.append((utc, name, float(p[1]), float(p[3]), float(p[4]), float(p[2]), float(p[5])))
            except:
                continue
        conn.executemany('INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', rows)
        conn.commit()
        print(f'{name}: saved {len(rows)} bars\n')

conn.close()
print('DONE')
