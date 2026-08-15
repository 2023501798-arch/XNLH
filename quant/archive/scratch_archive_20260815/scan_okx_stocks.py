"""Scan OKX for available US stock token SWAPs."""
import sys, json, requests

sys.stdout.reconfigure(encoding='utf-8')

resp = requests.get('https://www.okx.com/api/v5/public/instruments', params={'instType': 'SWAP'}, timeout=15)
data = resp.json()

stock_keywords = ['SNDK','MU','NVDA','SOXL','TSLA','AAPL','GOOGL','MSFT','AMZN',
                  'META','AMD','INTC','QCOM','AVGO','TSM','ASML','NXPI','AMAT',
                  'LRCX','ON','MCHP','ADI','TXN','SWKS','MPWR','KLAC','ENTG',
                  'SLAB','POWI','SYNA','CRUS','OAKS','WOLF','COIN','MSTR','MARA']

stock_tokens = []
for inst in data.get('data', []):
    inst_id = inst['instId']
    if any(kw in inst_id for kw in stock_keywords):
        stock_tokens.append(inst)

# Also check SPOT
resp2 = requests.get('https://www.okx.com/api/v5/public/instruments', params={'instType': 'SPOT'}, timeout=15)
data2 = resp2.json()
spot_tokens = []
for inst in data2.get('data', []):
    inst_id = inst['instId']
    if any(kw in inst_id for kw in stock_keywords):
        spot_tokens.append(inst)

print(f'SWAP stock tokens: {len(stock_tokens)}')
for s in sorted(stock_tokens, key=lambda x: x['instId']):
    print(f"  SWAP  {s['instId']:20s} state={s.get('state','?'):8s} ctVal={s.get('ctVal','?')} ctValCcy={s.get('ctValCcy','?')}")

print(f'\nSPOT stock tokens: {len(spot_tokens)}')
for s in sorted(spot_tokens, key=lambda x: x['instId']):
    print(f"  SPOT  {s['instId']:20s} state={s.get('state','?'):8s}")
