import sys
import os
sys.path.insert(0, os.path.abspath('quant'))
import unittest
from unittest.mock import MagicMock
from trading.models import AlphaSignal, Direction, OrderType, OrderStatus, TradeIntent, Order
from trading.order_manager import OrderManager

class TestAtomicReversal(unittest.TestCase):
    def test_reversal_flow(self):
        order_mgr = OrderManager()
        
        # 假设当前持仓为 LONG
        positions = {'BTC': {'side': 'long', 'quantity': 0.002, 'entry_price': 66000}}
        
        # 收到 SHORT 信号意图
        intent_short = TradeIntent(
            symbol='BTC',
            direction=Direction.SHORT,
            weight=0.3,
            score=-0.02,
            confidence=0.9,
            alpha_name='oiv_chg_6h',
            stop_loss=0.05,
            take_profit=0.05,
            trailing_sl=0.04,
            timeout_hours=24,
            reason='Score=-0.02'
        )
        
        # 模拟引擎在 process_signals 中发现反手，调用了 _execute_exit 弹走旧持仓
        positions.pop('BTC', None)
        
        # 紧接着 OrderManager 处理 SHORT intent
        order = order_mgr.process_intent(intent_short, current_price=66500, capital=550, positions=positions)
        
        self.assertIsNotNone(order)
        self.assertEqual(order.direction, Direction.SHORT)
        self.assertEqual(order.symbol, 'BTC')
        print("  ATOMIC REVERSAL UNIT TEST PASSED: SHORT order generated successfully after exiting LONG position!")

if __name__ == '__main__':
    unittest.main()
