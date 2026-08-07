"""检查各币20档盘口能覆盖多少USDT"""
import ccxt

ex = ccxt.okx({'enableRateLimit': True})

for sym in ['SNDK/USDT:USDT', 'BTC/USDT:USDT', 'SKHYNIX/USDT:USDT', 'MU/USDT:USDT']:
    ob = ex.fetch_order_book(sym, limit=20)
    bids = ob['bids']
    asks = ob['asks']

    bid_usd = sum(b[0] * b[1] for b in bids)
    ask_usd = sum(a[0] * a[1] for a in asks)

    # 覆盖1000U需要几档
    cum = 0
    n1000 = 0
    for b in bids:
        cum += b[0] * b[1]
        n1000 += 1
        if cum >= 1000:
            break

    cum = 0
    n1000a = 0
    for a in asks:
        cum += a[0] * a[1]
        n1000a += 1
        if cum >= 1000:
            break

    # 覆盖5000U
    cum = 0
    n5000 = 0
    for b in bids:
        cum += b[0] * b[1]
        n5000 += 1
        if cum >= 5000:
            break

    print(f'{sym}:')
    print(f'  best bid: {bids[0][0]:.4f} x {bids[0][1]:.2f} = ${bids[0][0]*bids[0][1]:.0f}')
    print(f'  best ask: {asks[0][0]:.4f} x {asks[0][1]:.2f} = ${asks[0][0]*asks[0][1]:.0f}')
    print(f'  20档 bid: ${bid_usd:,.0f}  ask: ${ask_usd:,.0f}')
    print(f'  1000U 需要: bid {n1000}档, ask {n1000a}档')
    print(f'  5000U 需要: bid {n5000}档')
    print()
