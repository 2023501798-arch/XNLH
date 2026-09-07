"""
Hyperliquid 去中心化 L1 量化子系统
===================================
长久化自托管交易基础设施:
- Agent Wallet 权限隔离 (冷钱包掌管资产, 仅授权交易权限)
- XYZ-* 美股/韩股标的映射与行情保鲜
- 链上极速订单簿撮合与同源策略执行
"""

__version__ = "0.1.0"

from quant.hl.symbols import SymbolResolver, get_symbol_resolver
from quant.hl.signer import HyperliquidSigner
from quant.hl.broker import HyperliquidBroker, HyperliquidExchangeAdapter

__all__ = [
    "SymbolResolver",
    "get_symbol_resolver",
    "HyperliquidSigner",
    "HyperliquidBroker",
    "HyperliquidExchangeAdapter",
]
