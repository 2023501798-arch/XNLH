"""
Binance Filter — 币安可交易标的过滤
=====================================
检查美股标的在币安 USDT 永续合约中是否有对应的 Stock Token。

数据来源:
1. 本地已知列表 (config.BINANCE_STOCK_TOKENS) — 静态
2. 币安 fapiPublicGetExchangeInfo — 动态查询 (可选, 需 API key)
"""

import os
import sys
from typing import List, Dict, Set

from config import BINANCE_STOCK_TOKENS


def get_known_binance_symbols() -> Set[str]:
    """获取本地已知币安 Stock Token 列表"""
    return BINANCE_STOCK_TOKENS


def query_binance_symbols(api_key: str = None, api_secret: str = None) -> Set[str]:
    """动态查询币安交易所可交易的 Stock Token"""
    try:
        from quant.trading.exchange import BinanceExchange
        ex = BinanceExchange(api_key, api_secret)
        info = ex.client.fapiPublicGetExchangeInfo()
        symbols = set()
        for s in info.get('symbols', []):
            sym = s.get('symbol', '')
            # Stock Token 格式: XXXUSDT (如 SNDKUSDT, MUUSDT)
            # 过滤掉普通加密货币，只保留 Stock Token
            # 币安 Stock Token 通常有 underlying 字段
            if sym.endswith('USDT') and s.get('underlyingType') == 'STOCK':
                # 去掉 USDT 后缀
                base = sym.replace('USDT', '')
                symbols.add(base)
        return symbols
    except Exception as e:
        print(f"  [BinanceFilter] Failed to query exchange: {e}")
        print(f"  [BinanceFilter] Falling back to static list")
        return get_known_binance_symbols()


def filter_tradable(us_stocks: List[str], use_live: bool = False) -> Dict[str, bool]:
    """
    过滤美股标的，返回哪些在币安可交易。

    Args:
        us_stocks: 美股标的列表
        use_live: 是否动态查询币安

    Returns:
        {symbol: tradable} 字典
    """
    if use_live:
        binance_syms = query_binance_symbols()
    else:
        binance_syms = get_known_binance_symbols()

    result = {}
    for sym in us_stocks:
        tradable = sym in binance_syms
        result[sym] = tradable
        status = "TRADEABLE" if tradable else "---"
        print(f"  {sym:10s} {status}")

    tradable_count = sum(1 for v in result.values() if v)
    print(f"\n  Tradable: {tradable_count}/{len(us_stocks)} symbols on Binance")
    return result


if __name__ == '__main__':
    # 测试: 用静态列表过滤所有已知美股标的
    from config import SECTOR_MAP
    result = filter_tradable(list(SECTOR_MAP.keys()))
