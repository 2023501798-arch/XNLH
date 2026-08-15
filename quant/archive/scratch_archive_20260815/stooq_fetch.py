"""Fetch US stock data from Stooq by solving its JS PoW challenge."""
import sys, re, hashlib, time
sys.stdout.reconfigure(encoding='utf-8')
import requests

S = requests.Session()
S.headers.update({'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0'})
BASE = 'https://stooq.com'


def solve_and_verify():
    r = S.get(BASE + '/q/d/l/', timeout=20)
    m = re.search(r'const c="([^"]+)",d=(\d+)', r.text)
    if not m:
        if 'Date,Open' in r.text:
            return True
        print('no challenge, unexpected:', r.text[:120])
        return False
    c, d = m.group(1), int(m.group(2))
    target = '0' * d
    n = 0
    t0 = time.time()
    while True:
        if hashlib.sha256((c + str(n)).encode()).hexdigest().startswith(target):
            break
        n += 1
    vr = S.post(BASE + '/__verify', data={'c': c, 'n': str(n)}, timeout=20)
    print(f'PoW solved n={n} in {time.time()-t0:.1f}s verify={vr.status_code}')
    S.get(BASE + '/', timeout=20)
    return vr.ok


def fetch_csv(sym):
    r = S.get(f'{BASE}/q/d/l/?s={sym}.us&i=d', timeout=20)
    return r.text


if __name__ == '__main__':
    if not solve_and_verify():
        sys.exit(1)
    import os
    for sym in ['sndk', 'mu']:
        txt = fetch_csv(sym)
        if 'Access denied' in txt:
            S2 = requests.Session()
            S2.headers.update({'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0'})
            m = None
            r = S2.get(BASE + '/q/d/l/', timeout=20, proxies={'http': 'http://127.0.0.1:10808', 'https': 'http://127.0.0.1:10808'})
            m = re.search(r'const c="([^"]+)",d=(\d+)', r.text)
            if m:
                c, d = m.group(1), int(m.group(2))
                target = '0' * d
                n = 0
                while not hashlib.sha256((c + str(n)).encode()).hexdigest().startswith(target):
                    n += 1
                S2.post(BASE + '/__verify', data={'c': c, 'n': str(n)}, timeout=20)
                S2.get(BASE + '/', timeout=20)
                txt = S2.get(f'{BASE}/q/d/l/?s={sym}.us&i=d', timeout=20,
                             proxies={'http': 'http://127.0.0.1:10808', 'https': 'http://127.0.0.1:10808'}).text
        lines = txt.strip().splitlines()
        print(f'--- {sym}: {len(lines)} lines | head: {lines[0][:60]}')
        print(f'    tail: {lines[-1][:60] if len(lines) > 1 else "EMPTY"}')
