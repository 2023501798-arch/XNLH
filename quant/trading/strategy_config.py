"""Read-only strategy sizing & symbol filter parameters for backtest parity."""

from quant.backtest.presets import get_profile

_LIVE_PROFILE = get_profile('live_hl')

SYMBOL_CONFIG = {
    'SNDK': {
        'weight': 0.75,
        'step_size': 0.01,
        'min_qty': 0.01,
        'min_cost': 5,
        'price_precision': 2,
    },
    'SPCX': {
        'weight': 0.25,
        'step_size': 0.01,
        'min_qty': 0.01,
        'min_cost': 5,
        'price_precision': 2,
    },
}

UNIVERSE = list(SYMBOL_CONFIG.keys())
WEIGHTS = {sym: cfg['weight'] for sym, cfg in SYMBOL_CONFIG.items()}
LEVERAGE = _LIVE_PROFILE['leverage']


def get_step_size(symbol):
    return SYMBOL_CONFIG.get(symbol, {}).get('step_size', 0.001)


def get_min_qty(symbol):
    return SYMBOL_CONFIG.get(symbol, {}).get('min_qty', 0.001)


def get_min_cost(symbol):
    return SYMBOL_CONFIG.get(symbol, {}).get('min_cost', 5)


def get_price_precision(symbol):
    return SYMBOL_CONFIG.get(symbol, {}).get('price_precision', 4)
