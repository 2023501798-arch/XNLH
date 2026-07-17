"""
Scan ALL OKX USDT swap pairs - 7 day USDT volume ranking.
"""
import ccxt, time
from datetime import datetime, timedelta, timezone

ex = ccxt.okx({'enableRateLimit': True})
ex.load_markets()

swaps = [s for s in ex.symbols if s.endswith(':USDT')]
print(f'Total USDT swaps: {len(swaps)}')

since = int((datetime.now(timezone.utc) - timedelta(days=7)).timestamp() * 1000)

results = []
for i, sym in enumerate(swaps):
    try:
        candles = ex.fetch_ohlcv(sym, '1d', since=since, limit=7)
        if candles:
            total_vol_usdt = sum(c[4] * c[5] for c in candles)  # close * volume
            avg_price = sum(c[4] for c in candles) / len(candles)
            last_price = candles[-1][4]
            total_vol_coin = sum(c[5] for c in candles)
            results.append({
                'sym': sym.split('/')[0],
                'usdt_vol': total_vol_usdt,
                'avg_price': avg_price,
                'last_price': last_price,
                'days': len(candles),
            })
        if (i + 1) % 50 == 0:
            print(f'  [{i+1}/{len(swaps)}]...')
    except:
        pass

results.sort(key=lambda x: -x['usdt_vol'])

print(f'\n{"="*70}')
print(f'  OKX USDT永续合约 — 7天成交量排名')
print(f'{"="*70}')
print(f'\n{"#":>4} {"Symbol":<16} {"7D USDT Vol":>15} {"Price":>12} {"Days":>5}')
print(f'{"-"*55}')
for i, r in enumerate(results, 1):
    print(f'{i:>4} {r["sym"]:<16} {r["usdt_vol"]:>15,.0f} {r["last_price"]:>12.4f} {r["days"]:>5}')
