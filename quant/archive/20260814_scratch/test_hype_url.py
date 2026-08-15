import requests

BASE = 'https://data.binance.vision'

# Test various possible URLs on data.binance.vision
urls = [
    f'{BASE}/data/futures/um/monthly/klines/HYPEUSDT/1h/HYPEUSDT-1h-2025-06.zip',
    f'{BASE}/data/futures/um/monthly/klines/HYPEUSDT/1h/HYPEUSDT-1h-2025-07.zip',
    f'{BASE}/data/futures/um/daily/klines/HYPEUSDT/1h/HYPEUSDT-1h-2025-06-01.zip',
    f'{BASE}/data/futures/um/monthly/klines/HYPE/1h/HYPE-1h-2025-06.zip',
]

for u in urls:
    r = requests.head(u)
    print(f"{u} -> {r.status_code}")
