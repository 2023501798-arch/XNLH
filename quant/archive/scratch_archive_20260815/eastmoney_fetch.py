"""Fetch US stock 1h klines from EastMoney (free, no key, CN direct)."""
import sys, json
sys.stdout.reconfigure(encoding='utf-8')
import requests

S = requests.Session()
S.headers.update({'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0',
                  'Referer': 'https://quote.eastmoney.com/'})

URL = ('https://push2his.eastmoney.com/api/qt/stock/kline/get'
       '?secid={secid}&klt=60&fqt=1&lmt=500&end=20500101'
       '&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58')

for name, secid in [('SNDK', '105.SNDK'), ('MU', '105.MU')]:
    try:
        r = S.get(URL.format(secid=secid), timeout=20)
        d = r.json()
        data = d.get('data') or {}
        kl = data.get('klines') or []
        print(f'--- {name}: name={data.get("name")} | {len(kl)} bars')
        if kl:
            print(f'    first: {kl[0][:80]}')
            print(f'    last:  {kl[-1][:80]}')
    except Exception as e:
        print(f'{name}: FAIL {type(e).__name__}: {str(e)[:100]}')
