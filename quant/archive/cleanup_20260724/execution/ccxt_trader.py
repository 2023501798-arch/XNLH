"""
CCXT Trader — 统一交易所接口

使用 ccxt 库，支持 100+ 交易所。
当前默认: OKX

用法:
    from execution.ccxt_trader import CCXTTrader
    trader = CCXTTrader.exchange('okx', api_key='...', secret='...', passphrase='...')
    balance = trader.get_balance()
    ticker = trader.get_ticker('BTC/USDT:USDT')
"""

import ccxt
import logging
from typing import Dict, List, Optional
from dataclasses import dataclass

logger = logging.getLogger('ccxt_trader')


@dataclass
class Position:
    """持仓信息"""
    symbol: str
    side: str           # 'long' / 'short'
    size: float         # 合约张数
    entry_price: float
    leverage: float
    unrealized_pnl: float
    notional: float


@dataclass
class Balance:
    """账户余额"""
    equity: float
    available: float
    frozen: float
    currency: str = 'USDT'


class CCXTTrader:
    """
    CCXT 交易接口

    统一封装 ccxt，提供简洁的交易 API。
    支持: OKX, Binance, Bybit, etc.
    """

    def __init__(self, exchange: ccxt.Exchange):
        self._exchange = exchange
        self._markets = None

    @classmethod
    def exchange(
        cls,
        name: str = 'okx',
        api_key: str = '',
        secret: str = '',
        passphrase: str = '',
        sandbox: bool = False,
        proxy: str = None,
    ) -> 'CCXTTrader':
        """
        创建交易所实例

        Args:
            name:       交易所名称 ('okx', 'binance', 'bybit', etc.)
            api_key:    API Key
            secret:     API Secret
            passphrase: Passphrase (OKX 需要)
            sandbox:    是否使用模拟盘
            proxy:      代理地址 ('http://127.0.0.1:7892')

        Returns:
            CCXTTrader 实例
        """
        exchange_class = getattr(ccxt, name, None)
        if exchange_class is None:
            raise ValueError(f"Unsupported exchange: {name}")

        config = {
            'apiKey': api_key,
            'secret': secret,
            'enableRateLimit': True,
        }

        # 代理配置
        if proxy:
            config['proxies'] = {
                'http': proxy,
                'https': proxy,
            }

        if passphrase:
            config['password'] = passphrase

        if sandbox:
            config['sandbox'] = True

        ex = exchange_class(config)

        # 加载市场
        try:
            ex.load_markets()
            logger.info(f"Connected to {name}, {len(ex.markets)} markets loaded")
        except Exception as e:
            logger.error(f"Failed to connect to {name}: {e}")
            raise

        return cls(ex)

    @property
    def exchange_id(self) -> str:
        return self._exchange.id

    def get_balance(self, currency: str = 'USDT') -> Balance:
        """
        获取账户余额

        Args:
            currency: 币种 (默认 USDT)

        Returns:
            Balance
        """
        try:
            balance = self._exchange.fetch_balance()
            usdt = balance.get(currency, {})
            return Balance(
                equity=float(usdt.get('total', 0)),
                available=float(usdt.get('free', 0)),
                frozen=float(usdt.get('used', 0)),
                currency=currency,
            )
        except Exception as e:
            logger.error(f"Failed to fetch balance: {e}")
            return Balance(0, 0, 0, currency)

    def get_positions(self, symbol: str = None) -> List[Position]:
        """
        获取持仓

        Args:
            symbol: 交易对 (可选, None=全部)

        Returns:
            List[Position]
        """
        try:
            positions = self._exchange.fetch_positions([symbol] if symbol else None)
            result = []
            for p in positions:
                if float(p.get('contracts', 0)) > 0:
                    result.append(Position(
                        symbol=p.get('symbol', ''),
                        side=p.get('side', ''),
                        size=float(p.get('contracts', 0)),
                        entry_price=float(p.get('entryPrice', 0)),
                        leverage=float(p.get('leverage', 1)),
                        unrealized_pnl=float(p.get('unrealizedPnl', 0)),
                        notional=float(p.get('notional', 0)),
                    ))
            return result
        except Exception as e:
            logger.error(f"Failed to fetch positions: {e}")
            return []

    def get_ticker(self, symbol: str = 'BTC/USDT:USDT') -> Dict:
        """
        获取行情

        Args:
            symbol: 交易对

        Returns:
            Dict with 'last', 'bid', 'ask', 'volume', etc.
        """
        try:
            ticker = self._exchange.fetch_ticker(symbol)
            return {
                'symbol': symbol,
                'last': float(ticker.get('last', 0)),
                'bid': float(ticker.get('bid', 0)),
                'ask': float(ticker.get('ask', 0)),
                'volume': float(ticker.get('baseVolume', 0)),
                'change': float(ticker.get('percentage', 0)),
            }
        except Exception as e:
            logger.error(f"Failed to fetch ticker: {e}")
            return {}

    def get_ohlcv(
        self,
        symbol: str = 'BTC/USDT:USDT',
        timeframe: str = '4h',
        limit: int = 300,
    ) -> 'pd.DataFrame':
        """
        获取 K 线数据

        Args:
            symbol:    交易对
            timeframe: 时间框架 ('1m', '5m', '15m', '1h', '4h', '1d')
            limit:     数量

        Returns:
            DataFrame with columns: open, high, low, close, vol
        """
        import pandas as pd
        try:
            ohlcv = self._exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
            df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'vol'])
            df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
            df = df.set_index('timestamp')
            return df
        except Exception as e:
            logger.error(f"Failed to fetch OHLCV: {e}")
            return pd.DataFrame()

    def create_order(
        self,
        symbol: str,
        side: str,           # 'buy' / 'sell'
        order_type: str,     # 'market' / 'limit'
        amount: float,
        price: float = None,
        params: Dict = None,
    ) -> Dict:
        """
        创建订单

        Args:
            symbol:      交易对
            side:        'buy' / 'sell'
            order_type:  'market' / 'limit'
            amount:      数量
            price:       价格 (限价单必填)
            params:      额外参数

        Returns:
            订单信息 Dict
        """
        try:
            order = self._exchange.create_order(
                symbol=symbol,
                type=order_type,
                side=side,
                amount=amount,
                price=price,
                params=params or {},
            )
            logger.info(f"Order created: {order.get('id')} {side} {amount} {symbol}")
            return order
        except Exception as e:
            logger.error(f"Failed to create order: {e}")
            return {'error': str(e)}

    def cancel_order(self, order_id: str, symbol: str) -> bool:
        """取消订单"""
        try:
            self._exchange.cancel_order(order_id, symbol)
            logger.info(f"Order cancelled: {order_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to cancel order: {e}")
            return False

    def set_leverage(self, symbol: str, leverage: int) -> bool:
        """设置杠杆"""
        try:
            self._exchange.set_leverage(leverage, symbol)
            logger.info(f"Leverage set to {leverage}x for {symbol}")
            return True
        except Exception as e:
            logger.error(f"Failed to set leverage: {e}")
            return False

    def get_market_info(self, symbol: str) -> Dict:
        """获取市场信息"""
        try:
            market = self._exchange.market(symbol)
            return {
                'symbol': market.get('symbol'),
                'base': market.get('base'),
                'quote': market.get('quote'),
                'precision': market.get('precision'),
                'limits': market.get('limits'),
                'contract': market.get('contract', False),
                'contractSize': market.get('contractSize', 1),
            }
        except Exception as e:
            logger.error(f"Failed to get market info: {e}")
            return {}


def create_okx_trader(
    api_key: str = '',
    secret: str = '',
    passphrase: str = '',
    sandbox: bool = False,
    proxy: str = None,
) -> CCXTTrader:
    """
    创建 OKX 交易器 (便捷函数)

    Args:
        api_key:    API Key
        secret:     API Secret
        passphrase: Passphrase
        sandbox:    是否使用模拟盘
        proxy:      代理地址 ('http://127.0.0.1:7892')

    Returns:
        CCXTTrader 实例
    """
    return CCXTTrader.exchange(
        name='okx',
        api_key=api_key,
        secret=secret,
        passphrase=passphrase,
        sandbox=sandbox,
        proxy=proxy,
    )
