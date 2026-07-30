"""
Execution Engine — Handles order execution.
============================================
Receives: TradeIntent
Outputs: Orders (submitted to exchange)
Does NOT decide what to buy/sell. Only executes.
"""
import uuid
from datetime import datetime
from typing import Optional, List

from trading.models import (
    TradeIntent, Order, OrderType, OrderStatus, Direction
)


class ExecutionEngine:
    """
    Execution Engine v1.
    Responsible for:
    - Converting TradeIntents to Orders
    - Submitting orders to exchange
    - Tracking order status
    - Handling retries
    """

    def __init__(self, exchange_adapter):
        self.exchange = exchange_adapter
        self.orders = {}  # {order_id: Order}

    def execute_intent(self, intent: TradeIntent, current_price: float,
                       capital: float) -> Optional[Order]:
        """
        Execute a TradeIntent.

        Args:
            intent: TradeIntent from Risk Controller
            current_price: Current market price
            capital: Available capital

        Returns: Order if submitted, None if failed
        """
        # Calculate quantity
        position_value = capital * intent.weight
        quantity = position_value / current_price

        # Determine order type
        # For real/paper trading (ExchangeAdapter), force MARKET order to prevent stuck limit orders
        if self.exchange.__class__.__name__ == 'ExchangeAdapter':
            order_type = OrderType.MARKET
            price = None
        else:
            # Shadow mode: LONG is MARKET, SHORT is LIMIT (original behavior)
            if intent.direction == Direction.LONG:
                order_type = OrderType.MARKET
                price = None
            else:
                order_type = OrderType.LIMIT
                price = current_price  # Limit at current price

        # Create order
        order = Order(
            id=str(uuid.uuid4())[:8],
            symbol=intent.symbol,
            direction=intent.direction,
            order_type=order_type,
            quantity=quantity,
            price=price,
            intent=intent,
        )

        # Submit to exchange
        success = self.exchange.submit_order(order)
        if success:
            self.orders[order.id] = order
            return order

        return None

    def execute_exit(self, symbol: str, direction: Direction,
                     quantity: float, reason: str) -> Optional[Order]:
        """
        Execute an exit order.

        Args:
            symbol: Symbol to exit
            direction: Current position direction (exit is opposite)
            quantity: Quantity to exit
            reason: Exit reason

        Returns: Order if submitted
        """
        # Exit is opposite direction
        exit_direction = Direction.SHORT if direction == Direction.LONG else Direction.LONG

        order = Order(
            id=str(uuid.uuid4())[:8],
            symbol=symbol,
            direction=exit_direction,
            order_type=OrderType.MARKET,  # Always market for exits
            quantity=quantity,
            price=None,
            intent=None,
        )

        success = self.exchange.submit_order(order)
        if success:
            self.orders[order.id] = order
            return order

        return None

    def get_order_status(self, order_id: str) -> Optional[Order]:
        """Get current order status."""
        if order_id in self.orders:
            order = self.orders[order_id]
            # Update from exchange
            self.exchange.update_order(order)
            return order
        return None

    def cancel_order(self, order_id: str) -> bool:
        """Cancel an order."""
        if order_id in self.orders:
            order = self.orders[order_id]
            return self.exchange.cancel_order(order)
        return False

    def get_pending_orders(self) -> List[Order]:
        """Get all pending orders."""
        return [o for o in self.orders.values()
                if o.status in (OrderStatus.PENDING, OrderStatus.SUBMITTED)]
