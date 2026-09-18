"""
Black-Scholes 期权定价模块
=========================
独立计算理论价格、隐含波动率、全链 Greeks。

用法:
    from options.pricing import call_price, put_price, implied_vol, delta
"""
from options.pricing.pricing import (
    call_price,
    put_price,
    option_price,
    delta,
    gamma,
    theta,
    vega,
    implied_vol,
    compute_greeks_batch,
)

__all__ = [
    'call_price',
    'put_price',
    'option_price',
    'delta',
    'gamma',
    'theta',
    'vega',
    'implied_vol',
    'compute_greeks_batch',
]