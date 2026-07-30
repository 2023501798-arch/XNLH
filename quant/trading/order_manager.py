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

    def __init__(self, max_history: int = 1000):
        self.pending_orders: Dict[str, Order] = {}  # {symbol: Order}
        self.order_history: List[Order] = []
        self.max_history = max_history  # 最大历史记录数量

    def process_intent(self, intent: TradeIntent,
                       current_price: float,
                       capital: float,
                       positions: Dict[str, Position],
                       available_free_margin: Optional[float] = None) -> Optional[Order]:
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
                # 限制历史记录数量，防止内存泄漏
                if len(self.order_history) > self.max_history:
                    self.order_history = self.order_history[-self.max_history:]
                return order
            return None

        # Check 3: Position conflict
        if symbol in positions:
            pos = positions[symbol]
            if hasattr(pos, 'direction'):
                pos_dir = pos.direction
            else:
                pos_dir = Direction.LONG if pos.get('side') == 'long' else Direction.SHORT
            if pos_dir == intent.direction:
                print(f'  ORDER_MGR: Already {pos_dir.name} {symbol}, skipping')
                return None
            # Reversal: Engine has already executed exit for old position in _execute_exit.
            # Continue to generate new direction order.

        # Check 4: Calculate quantity with Sweep Remaining Margin logic
        import math
        STEP_SIZE = {'BTC': 0.001, 'HYPE': 0.01, 'ZEC': 0.001}
        MIN_QTY = {'BTC': 0.001, 'HYPE': 0.01, 'ZEC': 0.001}
        MIN_COST = {'BTC': 5, 'HYPE': 5, 'ZEC': 5}

        target_value = capital * intent.weight

        # 扫尾模式：若传入剩余自由保证金，最后一仓自动倾斜使用全部剩余可用保证金 (留 2% 手续费)
        if available_free_margin is not None and available_free_margin > 0:
            position_value = min(target_value, available_free_margin * 0.98)
        else:
            position_value = target_value

        raw_quantity = position_value / current_price
        step = STEP_SIZE.get(symbol, 0.001)
        quantity = math.floor(raw_quantity / step) * step

        if quantity < MIN_QTY.get(symbol, 0.001):
            print(f'  ORDER_MGR: Quantity {quantity} below min quantity for {symbol}, skipping')
            return None
        MIN_COST = {'BTC': 5, 'HYPE': 5, 'ZEC': 5}

        step = STEP_SIZE.get(symbol, 0.001)
        min_qty = MIN_QTY.get(symbol, 0.001)
        min_cost = MIN_COST.get(symbol, 5)

        # 统一精度round
        quantity = round(quantity / step) * step
        quantity = round(quantity, 8)  # 浮点精度保护

        # 最小数量检查
        if quantity < min_qty:
            print(f'  ORDER_MGR: Quantity {quantity} < minQty {min_qty} for {symbol}, skipping')
            return None

        # 最小金额检查
        if quantity * current_price < min_cost:
            print(f'  ORDER_MGR: Order value {quantity * current_price:.2f} < minCost {min_cost} for {symbol}, skipping')
            return None

        # Check 5: Determine order type - Market for both to ensure immediate execution and alignment
        order_type = OrderType.MARKET
        price = None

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
        # 限制历史记录数量，防止内存泄漏
        if len(self.order_history) > self.max_history:
            self.order_history = self.order_history[-self.max_history:]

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
        # 限制历史记录数量，防止内存泄漏
        if len(self.order_history) > self.max_history:
            self.order_history = self.order_history[-self.max_history:]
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
