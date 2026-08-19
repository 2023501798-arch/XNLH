"""
Symbol Pool Configuration (Centralized Management)
==================================================
Classifies assets into CRYPTO_PERP (24/7) vs US_STOCK_TOKEN (US_MARKET).
"""

SYMBOL_POOL = [
    {"symbol": "HYPE", "type": "CRYPTO_PERP",    "exchange": "binance-usdt-perp", "sessions": "24_7"},
    {"symbol": "ZEC",  "type": "CRYPTO_PERP",    "exchange": "binance-usdt-perp", "sessions": "24_7"},
    {"symbol": "ETH",  "type": "CRYPTO_PERP",    "exchange": "binance-usdt-perp", "sessions": "24_7"},
    {"symbol": "BTC",  "type": "CRYPTO_PERP",    "exchange": "binance-usdt-perp", "sessions": "24_7"},
    # US Stock Tokens
    {"symbol": "SNDK", "type": "US_STOCK_TOKEN", "exchange": "TBD", "underlying": "SNDK", "sessions": "US_MARKET"},
    {"symbol": "MU",   "type": "US_STOCK_TOKEN", "exchange": "TBD", "underlying": "MU",   "sessions": "US_MARKET"},
]

SYMBOL_MAP = {s["symbol"]: s for s in SYMBOL_POOL}

def get_symbol_info(symbol: str) -> dict:
    """Returns symbol metadata or default crypto perp metadata."""
    return SYMBOL_MAP.get(symbol, {
        "symbol": symbol,
        "type": "CRYPTO_PERP",
        "exchange": "unknown",
        "sessions": "24_7"
    })
