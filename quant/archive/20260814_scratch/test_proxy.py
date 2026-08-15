"""Test connectivity to Binance API via common local proxy ports."""
import requests

PROXIES_TO_TRY = [
    None,  # direct
    "http://127.0.0.1:7890",
    "http://127.0.0.1:7892",
    "http://127.0.0.1:10809",
    "http://127.0.0.1:1087",
    "http://127.0.0.1:8080",
    "socks5://127.0.0.1:7891",
    "socks5://127.0.0.1:10808",
    "socks5://127.0.0.1:1080",
]

URL = "https://fapi.binance.com/fapi/v1/ping"

for proxy in PROXIES_TO_TRY:
    proxies = {"http": proxy, "https": proxy} if proxy else None
    label = proxy if proxy else "direct"
    try:
        r = requests.get(URL, proxies=proxies, timeout=8)
        print(f"OK  [{label}]: {r.status_code} {r.text[:50]}")
    except Exception as e:
        print(f"FAIL[{label}]: {e}")
