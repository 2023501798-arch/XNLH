import sys
sys.stdout.reconfigure(encoding='utf-8')
import requests

YAHOO = 'https://query1.finance.yahoo.com/v8/finance/chart/SNDK?range=1d&interval=1h'
BINANCE = 'https://fapi.binance.com/fapi/v1/time'

for label, proxy in [
    ('http-10808', 'http://127.0.0.1:10808'),
    ('http-10809', 'http://127.0.0.1:10809'),
    ('socks5-10808', 'socks5://127.0.0.1:10808'),
]:
    for name, url in [('yahoo', YAHOO), ('binance', BINANCE)]:
        try:
            r = requests.get(url, proxies={'http': proxy, 'https': proxy}, timeout=12)
            print(f'{label} -> {name}: HTTP {r.status_code}, {len(r.content)} bytes')
        except Exception as e:
            print(f'{label} -> {name}: FAIL {type(e).__name__}: {str(e)[:80]}')
