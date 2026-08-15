import sys
sys.stdout.reconfigure(encoding='utf-8')
import ccxt

PROXY = 'http://127.0.0.1:10808'
ex = ccxt.binance({
    'options': {'defaultType': 'future'},
    'proxies': {'http': PROXY, 'https': PROXY},
    'timeout': 20000,
})

markets = ex.load_markets()
print('markets loaded:', len(markets))

for s in ['SNDK', 'MU', 'NVDA', 'SOXL']:
    sym = f'{s}/USDT:USDT'
    if sym not in markets:
        print(f'{s}: MISSING')
        continue
    ohlcv = ex.fetch_ohlcv(sym, timeframe='1h', limit=5)
    t = ex.fetch_ticker(sym)
    last3 = [f"{c[4]:.2f}" for c in ohlcv[-3:]]
    print(f'{s}: last={t["last"]} | last3 1h closes={last3} | 24h vol={t.get("quoteVolume"):.0f} USDT')
