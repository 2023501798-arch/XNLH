"""
执行层 — 交易所接口

使用 ccxt 统一交易所 API。
支持: OKX, Binance, Bybit, etc.

用法:
    from execution.ccxt_trader import CCXTTrader, create_okx_trader
    trader = create_okx_trader(api_key='...', secret='...', passphrase='...')
"""

from .ccxt_trader import CCXTTrader, create_okx_trader, Position, Balance

__all__ = ['CCXTTrader', 'create_okx_trader', 'Position', 'Balance']
