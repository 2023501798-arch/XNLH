"""
Order Manager — Manages order lifecycle.
=========================================
Sits between Risk and Execution.
Responsible for:
- Duplicate prevention
- Position conflict check
- Order generation
- Cancel/replace logic
- Pending order management

Does NOT submit orders. That's Execution's job.
"""
import uuid
from datetime import datetime
from typing import List, Optional, Dict

from trading.models import (
    TradeIntent, Order, OrderType, OrderStatus, Direction, Position
)


class OrderManager:
    """
    Order Manager v1.
    """

    def __init__(self):
        self.pending_orders: Dict[str, Order] = {}  # {symbol: Order}
        self.order_history: List[Order] = []

    def process_intent(self, intent: TradeIntent,
                       current_price: float,
                       capital: float,
                       positions: Dict[str, Position]) -> Optional[Order]:
        """
        Process a TradeIntent into an Order.

        Args:
            intent: TradeIntent from Risk Controller
            current_price: Current market price
            capital: Available capital
            positions: Current open positions

        Returns: Order if approved, None if rejected
        """
        symbol = intent.symbol

        # Check 1: Duplicate order
        if symbol in self.pending_orders:
            print(f'  ORDER_MGR: Duplicate order for {symbol}, skipping')
            return None

        # Check 2: FLAT signal = exit order
        if intent.direction == Direction.FLAT:
            if symbol in positions:
                pos = positions[symbol]
                if hasattr(pos, 'direction'):
                    pos_dir = pos.direction
                    qty = pos.quantity
                else:
                    pos_dir = Direction.LONG if pos.get('side') == 'long' else Direction.SHORT
                    qty = pos.get('quantity', 0)
                order = Order(
                    id=str(uuid.uuid4())[:8],
                    symbol=symbol,
                    direction=Direction.FLAT,
                    order_type=OrderType.MARKET,
                    quantity=qty,
                    price=None,
                    intent=intent,
                )
                self.order_history.append(order)
                return order
            return None

        # Check 3: Position conflict — reversal handling
        if symbol in positions:
            pos = positions[symbol]
            if hasattr(pos, 'direction'):
                pos_dir = pos.direction
            else:
                pos_dir = Direction.LONG if pos.get('side') == 'long' else Direction.SHORT
            if pos_dir == intent.direction:
                print(f'  ORDER_MGR: Already {pos_dir.name} {symbol}, skipping')
                return None
            # Reversal: close existing position first, return FLAT order
            # The new position will be opened on the next cycle
            if hasattr(pos, 'quantity'):
                qty = pos.quantity
            else:
                qty = pos.get('quantity', 0)
            print(f'  ORDER_MGR: Reversal {pos_dir.name} -> {intent.direction.name} {symbol}, closing first')
            order = Order(
                id=str(uuid.uuid4())[:8],
                symbol=symbol,
                direction=Direction.FLAT,
                order_type=OrderType.MARKET,
                quantity=qty,
                price=None,
                intent=intent,
            )
            self.order_history.append(order)
            return order

        # Check 4: Calculate quantity
        position_value = capital * intent.weight
        quantity = position_value / current_price

        if quantity <= 0:
            print(f'  ORDER_MGR: Zero quantity for {symbol}, skipping')
            return None

        # Check 5: Determine order type
        # Buy: Market (taker) for speed
        # Sell: Limit (maker) for better price
        if intent.direction == Direction.LONG:
            order_type = OrderType.MARKET
            price = None
        else:
            order_type = OrderType.LIMIT
            price = current_price

        # Generate order
        order = Order(
            id=str(uuid.uuid4())[:8],
            symbol=symbol,
            direction=intent.direction,
            order_type=order_type,
            quantity=quantity,
            price=price,
            intent=intent,
        )

        # Track pending order
        self.pending_orders[symbol] = order
        self.order_history.append(order)

        return order

    def process_exit(self, symbol: str, direction: Direction,
                     quantity: float, reason: str,
                     current_price: float) -> Optional[Order]:
        """
        Process an exit order.

        Args:
            symbol: Symbol to exit
            direction: Current position direction
            quantity: Quantity to exit
            reason: Exit reason
            current_price: Current price

        Returns: Exit order
        """
        # Check for pending orders
        if symbol in self.pending_orders:
            print(f'  ORDER_MGR: Pending order exists for {symbol}, cancelling first')
            self.cancel_pending(symbol)

        # Exit is always market order
        exit_direction = Direction.SHORT if direction == Direction.LONG else Direction.LONG

        order = Order(
            id=str(uuid.uuid4())[:8],
            symbol=symbol,
            direction=exit_direction,
            order_type=OrderType.MARKET,
            quantity=quantity,
            price=None,
            intent=None,
        )

        self.order_history.append(order)
        return order

    def on_order_filled(self, order: Order):
        """Called when an order is filled."""
        if order.symbol in self.pending_orders:
            del self.pending_orders[order.symbol]

    def on_order_cancelled(self, order: Order):
        """Called when an order is cancelled."""
        if order.symbol in self.pending_orders:
            del self.pending_orders[order.symbol]

    def cancel_pending(self, symbol: str) -> bool:
        """Cancel pending order for a symbol."""
        if symbol in self.pending_orders:
            order = self.pending_orders[symbol]
            order.status = OrderStatus.CANCELLED
            del self.pending_orders[symbol]
            return True
        return False

    def cancel_all(self) -> List[Order]:
        """Cancel all pending orders."""
        cancelled = []
        for symbol in list(self.pending_orders.keys()):
            order = self.pending_orders[symbol]
            order.status = OrderStatus.CANCELLED
            cancelled.append(order)
            del self.pending_orders[symbol]
        return cancelled

    def get_pending(self) -> List[Order]:
        """Get all pending orders."""
        return list(self.pending_orders.values())

    def get_history(self, limit: int = 100) -> List[Order]:
        """Get order history."""
        return self.order_history[-limit:]
