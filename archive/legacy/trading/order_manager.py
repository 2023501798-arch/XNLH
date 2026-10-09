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
        from trading.strategy_config import get_step_size, get_min_qty, get_min_cost, LEVERAGE
        # B3c 修复 (2026-08-22 回炉): sizing 入口 fail-closed — 未知标的禁止落到 get_step_size
        # 的错误默认精度 (0.001/0.001/5) 上开出错误仓位, 直接抛错暴露配置缺口
        from trading.strategy_config import SYMBOL_CONFIG
        if symbol not in SYMBOL_CONFIG:
            raise ValueError(f"{symbol} 不在 SYMBOL_CONFIG, 拒绝sizing (未知标的默认精度风险)")

        # P1-4: weight 语义 = 保证金预算占比 → 名义 = 保证金 × leverage
        leverage = LEVERAGE
        sweep_mult = 0.95
        entry_type_str = 'market'
        try:
            from trading.strategy_config import config_manager
            cfg = config_manager.get_active_config()
            leverage = cfg.allocation_params.get('leverage', LEVERAGE)
            reserve_pct = cfg.behavior_params.get('sweep_reserve_pct', 0.05)
            sweep_mult = max(0.5, 1.0 - reserve_pct)
            entry_type_str = cfg.behavior_params.get('entry_order_type', 'market')
        except Exception:
            pass

        target_value = capital * intent.weight * leverage

        # B3a 修复 (2026-08-22 回炉): 预留余量由 sweep_reserve_pct 控制 (默认 5%)
        # 扫尾模式：若传入剩余自由保证金，最后一仓自动倾斜使用全部剩余可用保证金
        # free_margin 是保证金口径, 可支撑的名义 = free_margin × leverage
        if available_free_margin is not None:
            if not math.isfinite(available_free_margin) or available_free_margin <= 0:
                return None
            position_value = min(target_value, available_free_margin * leverage * sweep_mult)
        else:
            position_value = target_value

        # B3b 修复 (2026-08-22 回炉): 除法前校验 — current_price<=0 会 ZeroDivisionError 或算出负数量
        if current_price <= 0:
            raise ValueError(f"{symbol} 当前价非法: {current_price}")
        raw_quantity = position_value / current_price
        step = get_step_size(symbol)
        min_qty = get_min_qty(symbol)
        min_cost = get_min_cost(symbol)

        # P1修复: 统一使用 floor 向下取整，防止 round 向上取整导致超出可用保证金
        if not math.isfinite(step) or step <= 0:
            raise ValueError(f'{symbol} invalid step_size: {step}')
        quotient = raw_quantity / step
        quantity = math.floor(quotient + 1e-9 * max(1.0, abs(quotient))) * step
        quantity = round(quantity, 8)  # 浮点精度保护

        # 最小数量检查
        if quantity < min_qty:
            print(f'  ORDER_MGR: Quantity {quantity} < minQty {min_qty} for {symbol}, skipping')
            return None

        # 最小金额检查
        if quantity * current_price < min_cost:
            print(f'  ORDER_MGR: Order value {quantity * current_price:.2f} < minCost {min_cost} for {symbol}, skipping')
            return None

        # Check 5: Determine order type (受 entry_order_type 行为协议约束)
        order_type = OrderType.LIMIT if entry_type_str == 'limit' else OrderType.MARKET
        price = current_price if order_type == OrderType.LIMIT else None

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

    # B3d 修复 (2026-08-22 回炉): 整删死方法 process_exit — 全仓 grep 零调用方 (引擎平仓统一走 _execute_exit)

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
