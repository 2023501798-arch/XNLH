"""
Check orderbook structure for BTC and ETH.
Compare raw vs aggregated precision.
"""
import ccxt
from collections import defaultdict

ex = ccxt.okx({'enableRateLimit': True})
ex.load_markets()

for sym in ['BTC/USDT:USDT', 'ETH/USDT:USDT']:
    ob = ex.fetch_order_book(sym, limit=20)
    name = sym.split('/')[0]

    print(f'=== {name} Orderbook (raw 20 levels) ===')
    print(f'Bids: {len(ob["bids"])} levels')
    for i, b in enumerate(ob['bids'][:5]):
        print(f'  Bid {i+1}: price={b[0]:.2f}  qty={b[1]:.4f}  value={b[0]*b[1]:.0f} USDT')
    print(f'Asks: {len(ob["asks"])} levels')
    for i, a in enumerate(ob['asks'][:5]):
        print(f'  Ask {i+1}: price={a[0]:.2f}  qty={a[1]:.4f}  value={a[0]*a[1]:.0f} USDT')

    # Aggregate by price buckets
    if name == 'BTC':
        bucket_size = 10  # $10 buckets
    elif name == 'ETH':
        bucket_size = 1   # $1 buckets
    else:
        bucket_size = 0.1  # $0.10 buckets

    bid_agg = defaultdict(float)
    for b in ob['bids']:
        bucket = round(b[0] / bucket_size) * bucket_size
        bid_agg[bucket] += b[1]

    ask_agg = defaultdict(float)
    for a in ob['asks']:
        bucket = round(a[0] / bucket_size) * bucket_size
        ask_agg[bucket] += a[1]

    print(f'\n{name} Aggregated by \${bucket_size}:')
    print('Bids:')
    for p in sorted(bid_agg.keys(), reverse=True)[:5]:
        print(f'  \${p:>8}: {bid_agg[p]:.4f} {name}  ({p*bid_agg[p]:.0f} USDT)')
    print('Asks:')
    for p in sorted(ask_agg.keys())[:5]:
        print(f'  \${p:>8}: {ask_agg[p]:.4f} {name}  ({p*ask_agg[p]:.0f} USDT)')

    # Imbalance comparison
    raw_bid = sum(b[1] for b in ob['bids'][:20])
    raw_ask = sum(a[1] for a in ob['asks'][:20])
    raw_imb = (raw_bid - raw_ask) / (raw_bid + raw_ask) if (raw_bid + raw_ask) > 0 else 0

    agg_bid = sum(bid_agg.values())
    agg_ask = sum(ask_agg.values())
    agg_imb = (agg_bid - agg_ask) / (agg_bid + agg_ask) if (agg_bid + agg_ask) > 0 else 0

    print(f'\n  Raw imbalance (20 levels): {raw_imb:+.4f}')
    print(f'  Agg imbalance ({name} buckets): {agg_imb:+.4f}')
    print()
