"""
Exchange Adapter — Interface to exchange API.
=============================================
Abstracts exchange-specific logic.
Swap this file to switch exchanges (Binance → OKX).
"""
import ccxt
from typing import Optional

from trading.models import Order, OrderStatus


class ExchangeAdapter:
    """
    Exchange Adapter v1 — Binance Futures.
    """

    def __init__(self, api_key: str = '', api_secret: str = '',
                 testnet: bool = True, proxy: str = None):
        config = {
            'enableRateLimit': True,
            'options': {'defaultType': 'future'},
        }

        if api_key and api_secret:
            config['apiKey'] = api_key
            config['secret'] = api_secret

        if testnet:
            config['sandbox'] = True

        if proxy:
            config['proxies'] = {
                'http': proxy,
                'https': proxy,
            }

        self.exchange = ccxt.binance(config)

    def submit_order(self, order: Order) -> bool:
        """Submit order to exchange."""
        try:
            side = 'buy' if order.direction.value == 1 else 'sell'

            if order.order_type.value == 'market':
                result = self.exchange.create_market_order(
                    symbol=order.symbol,
                    side=side,
                    amount=order.quantity,
                )
            else:
                result = self.exchange.create_limit_order(
                    symbol=order.symbol,
                    side=side,
                    amount=order.quantity,
                    price=order.price,
                )

            order.exchange_order_id = result.get('id')
            order.status = OrderStatus.SUBMITTED
            return True

        except Exception as e:
            print(f'  ORDER FAILED: {e}')
            order.status = OrderStatus.REJECTED
            return False

    def update_order(self, order: Order) -> bool:
        """Update order status from exchange."""
        if not order.exchange_order_id:
            return False

        try:
            result = self.exchange.fetch_order(order.exchange_order_id, order.symbol)
            status = result.get('status', '')

            if status == 'closed':
                order.status = OrderStatus.FILLED
                order.filled_price = result.get('average', result.get('price'))
                order.filled_quantity = result.get('filled', order.quantity)
                order.fee = result.get('fee', {}).get('cost', 0)
            elif status == 'open':
                order.status = OrderStatus.SUBMITTED
            elif status == 'canceled':
                order.status = OrderStatus.CANCELLED

            return True

        except Exception as e:
            print(f'  UPDATE FAILED: {e}')
            return False

    def cancel_order(self, order: Order) -> bool:
        """Cancel an order."""
        if not order.exchange_order_id:
            return False

        try:
            self.exchange.cancel_order(order.exchange_order_id, order.symbol)
            order.status = OrderStatus.CANCELLED
            return True
        except Exception as e:
            print(f'  CANCEL FAILED: {e}')
            return False

    def get_balance(self) -> dict:
        """Get account balance."""
        try:
            balance = self.exchange.fetch_balance()
            return {
                'total': balance.get('total', {}).get('USDT', 0),
                'free': balance.get('free', {}).get('USDT', 0),
                'used': balance.get('used', {}).get('USDT', 0),
            }
        except Exception as e:
            print(f'  BALANCE FAILED: {e}')
            return {'total': 0, 'free': 0, 'used': 0}

    def get_positions(self) -> dict:
        """Get current positions."""
        try:
            positions = self.exchange.fetch_positions()
            result = {}
            for pos in positions:
                if float(pos.get('contracts', 0)) > 0:
                    result[pos['symbol']] = {
                        'side': pos.get('side', ''),
                        'quantity': float(pos.get('contracts', 0)),
                        'entry_price': float(pos.get('entryPrice', 0)),
                        'unrealized_pnl': float(pos.get('unrealizedPnl', 0)),
                    }
            return result
        except Exception as e:
            print(f'  POSITIONS FAILED: {e}')
            return {}

    def get_price(self, symbol: str) -> Optional[float]:
        """Get current price."""
        try:
            ticker = self.exchange.fetch_ticker(symbol)
            return ticker.get('last')
        except:
            return None
