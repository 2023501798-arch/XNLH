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

    def _ccxt_symbol(self, symbol: str) -> str:
        """Convert a base symbol like 'BTC' to CCXT symbol format like 'BTC/USDT:USDT'."""
        if '/' not in symbol:
            return f'{symbol}/USDT:USDT'
        return symbol

    def set_safe_leverage_and_margin_mode(self, symbols: list, leverage: int = 1) -> bool:
        """Set margin mode to CROSS and leverage to 1x for all trading symbols on Binance Futures."""
        success = True
        for symbol in symbols:
            ccxt_symbol = self._ccxt_symbol(symbol)
            try:
                # Set Margin Mode (CROSS)
                try:
                    self.exchange.set_margin_mode('CROSS', ccxt_symbol)
                    print(f'  {symbol}: Margin mode set to CROSS successfully.')
                except Exception as e:
                    # Ignore "No need to change margin type" errors
                    if 'No need to change margin type' not in str(e) and 'No change' not in str(e):
                        print(f'  {symbol}: Margin mode set failed: {e}')
                        success = False
                    else:
                        print(f'  {symbol}: Margin mode is already CROSS.')

                # Set Leverage
                try:
                    self.exchange.set_leverage(leverage, ccxt_symbol)
                    print(f'  {symbol}: Leverage set to {leverage}x successfully.')
                except Exception as e:
                    print(f'  {symbol}: Leverage set failed: {e}')
                    success = False

            except Exception as e:
                print(f'  {symbol}: Leverage and Margin setup failed: {e}')
                success = False
        return success

    def submit_order(self, order: Order) -> bool:
        """Submit order to exchange."""
        try:
            side = 'buy' if order.direction.value == 1 else 'sell'
            ccxt_symbol = self._ccxt_symbol(order.symbol)

            if order.order_type.value == 'market':
                result = self.exchange.create_market_order(
                    symbol=ccxt_symbol,
                    side=side,
                    amount=order.quantity,
                )
            else:
                result = self.exchange.create_limit_order(
                    symbol=ccxt_symbol,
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

    def submit_stop_loss(self, symbol: str, side: str, amount: float, stop_price: float) -> Optional[str]:
        """Submit a reduce-only STOP_MARKET order on the exchange."""
        try:
            ccxt_symbol = self._ccxt_symbol(symbol)
            params = {
                'stopPrice': round(stop_price, 4),  # Round to fit tick size
                'reduceOnly': True
            }
            result = self.exchange.create_order(
                symbol=ccxt_symbol,
                type='STOP_MARKET',
                side=side,
                amount=amount,
                price=None,
                params=params
            )
            return result.get('id')
        except Exception as e:
            print(f'  STOP LOSS SUBMISSION FAILED for {symbol}: {e}')
            return None

    def cancel_all_orders(self, symbol: str) -> bool:
        """Cancel all open orders for a symbol."""
        try:
            ccxt_symbol = self._ccxt_symbol(symbol)
            self.exchange.cancel_all_orders(ccxt_symbol)
            return True
        except Exception as e:
            print(f'  CANCEL ALL ORDERS FAILED for {symbol}: {e}')
            return False

    def update_order(self, order: Order) -> bool:
        """Update order status from exchange."""
        if not order.exchange_order_id:
            return False

        try:
            ccxt_symbol = self._ccxt_symbol(order.symbol)
            result = self.exchange.fetch_order(order.exchange_order_id, ccxt_symbol)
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
            ccxt_symbol = self._ccxt_symbol(order.symbol)
            self.exchange.cancel_order(order.exchange_order_id, ccxt_symbol)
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
        """Get current positions, normalized by base symbol (e.g. 'BTC' instead of 'BTC/USDT:USDT')."""
        try:
            positions = self.exchange.fetch_positions()
            result = {}
            for pos in positions:
                if float(pos.get('contracts', 0)) > 0:
                    ccxt_symbol = pos['symbol']
                    base_symbol = ccxt_symbol.split('/')[0]
                    result[base_symbol] = {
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
            ccxt_symbol = self._ccxt_symbol(symbol)
            ticker = self.exchange.fetch_ticker(ccxt_symbol)
            return ticker.get('last')
        except:
            return None
