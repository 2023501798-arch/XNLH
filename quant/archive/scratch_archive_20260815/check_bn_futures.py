import sys
sys.stdout.reconfigure(encoding='utf-8')
import ccxt

ex = ccxt.binance({'options': {'defaultType': 'future'}})
markets = ex.load_markets()
kws = ['SNDK', 'MU', 'NVDA', 'SOXL', 'TSLA', 'AAPL', 'MSFT', 'AMD', 'WDC', 'MSTR', 'COIN', 'SPY', 'QQQ']
found = sorted({s for s in markets for k in kws if k in s})
print(f'Binance futures total markets: {len(markets)}')
for f in found:
    m = markets[f]
    if m.get('active'):
        print(f"  {f} | base={m['base']} quote={m['quote']} type={m['type']}")
