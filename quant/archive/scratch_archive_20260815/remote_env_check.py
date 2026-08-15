import sys
try:
    import ccxt
    ex = ccxt.binance({'options': {'defaultType': 'future'}})
    markets = ex.load_markets()
    for s in ['SNDK', 'MU', 'NVDA', 'SOXL']:
        sym = f'{s}/USDT:USDT'
        if sym in markets:
            t = ex.fetch_ticker(sym)
            print(s, 'ALIVE last=', round(t['last'] or 0, 4))
        else:
            print(s, 'MISSING')
except Exception as e:
    print('ccxt err:', type(e).__name__, e)

try:
    import yfinance
    print('yfinance', yfinance.__version__, 'OK')
except ImportError:
    print('yfinance NOT INSTALLED')
