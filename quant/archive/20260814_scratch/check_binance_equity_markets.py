"""
Inspect Available US Equity / Semiconductor / Top Volume Perp Contracts on Binance
"""
import ccxt, json

exchange = ccxt.binance({
    'options': {'defaultType': 'future'}
})

try:
    markets = exchange.load_markets()
    symbols = list(markets.keys())
    
    print(f"Total Futures Markets on Binance: {len(symbols)}")
    
    keywords = ['SOXL', 'NVDA', 'TSLA', 'AAPL', 'MSFT', 'MU', 'WDC', 'SNDK', 'AMD', 'QQQ', 'SPY', 'GOLD', 'OIL']
    found = []
    for s in symbols:
        for k in keywords:
            if k in s:
                found.append(s)
                
    print("\nMatching Target High-Volume / Equity / Semi Contracts:")
    for f in sorted(list(set(found))):
        m = markets[f]
        print(f"  • {f} | Base: {m['base']} | Quote: {m['quote']} | Active: {m.get('active')}")
except Exception as e:
    print(f"Error loading markets: {e}")
