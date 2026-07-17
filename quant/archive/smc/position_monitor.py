"""
持仓监控模块

功能:
  - 定期检查持仓状态
  - 检测止损/止盈触发
  - 仓位校验（OKX 实际 vs 系统记录）
  - 异常告警
"""

import time
import logging
from datetime import datetime
from typing import Dict, List, Optional

logger = logging.getLogger('quant.position_monitor')


class PositionMonitor:
    """持仓监控器"""

    def __init__(self, trader, db, notifier=None):
        """
        Args:
            trader: OKXTrader 实例
            db: Database 实例
            notifier: Notifier 实例（可选）
        """
        self.trader = trader
        self.db = db
        self.notifier = notifier

        # 持仓缓存
        self._last_positions = []
        self._last_check_time = 0

    def check_positions(self) -> List[Dict]:
        """
        检查当前持仓

        Returns:
            持仓列表
        """
        try:
            positions = self.trader.get_all_positions()
            self._last_positions = positions
            self._last_check_time = time.time()
            return positions
        except Exception as e:
            logger.error(f"获取持仓失败: {e}")
            return self._last_positions

    def check_stop_loss_take_profit(self, positions: List[Dict]) -> List[Dict]:
        """
        检查止损/止盈触发

        Args:
            positions: 当前持仓列表

        Returns:
            触发的止损/止盈列表
        """
        triggered = []

        for pos in positions:
            symbol = pos.get('symbol', '')
            inst_id = pos.get('inst_id', '')
            side = pos.get('side', '')
            size = pos.get('size', 0)
            avg_price = pos.get('avg_price', 0)
            current_price = pos.get('current_price', 0)

            if size == 0 or avg_price == 0:
                continue

            # 获取该合约的止损/止盈订单
            try:
                algo_orders = self.trader.get_pending_algo_orders(inst_id)
                for order in algo_orders:
                    sl_px = float(order.get('slTriggerPx', 0) or 0)
                    tp_px = float(order.get('tpTriggerPx', 0) or 0)

                    # 检查止损触发
                    if sl_px > 0:
                        if side == 'long' and current_price <= sl_px:
                            triggered.append({
                                'type': 'stop_loss',
                                'symbol': symbol,
                                'inst_id': inst_id,
                                'side': side,
                                'size': size,
                                'entry_price': avg_price,
                                'trigger_price': sl_px,
                                'current_price': current_price,
                            })
                        elif side == 'short' and current_price >= sl_px:
                            triggered.append({
                                'type': 'stop_loss',
                                'symbol': symbol,
                                'inst_id': inst_id,
                                'side': side,
                                'size': size,
                                'entry_price': avg_price,
                                'trigger_price': sl_px,
                                'current_price': current_price,
                            })

                    # 检查止盈触发
                    if tp_px > 0:
                        if side == 'long' and current_price >= tp_px:
                            triggered.append({
                                'type': 'take_profit',
                                'symbol': symbol,
                                'inst_id': inst_id,
                                'side': side,
                                'size': size,
                                'entry_price': avg_price,
                                'trigger_price': tp_px,
                                'current_price': current_price,
                            })
                        elif side == 'short' and current_price <= tp_px:
                            triggered.append({
                                'type': 'take_profit',
                                'symbol': symbol,
                                'inst_id': inst_id,
                                'side': side,
                                'size': size,
                                'entry_price': avg_price,
                                'trigger_price': tp_px,
                                'current_price': current_price,
                            })

            except Exception as e:
                logger.warning(f"获取 {inst_id} 算法订单失败: {e}")

        return triggered

    def verify_position(self, symbol: str, expected_side: str, expected_size: float) -> Dict:
        """
        仓位校验

        Args:
            symbol: 标的
            expected_side: 期望方向
            expected_size: 期望数量

        Returns:
            {'match': bool, 'actual': dict, 'expected': dict}
        """
        try:
            actual = self.trader.get_position(symbol)
            actual_side = actual.get('side', '')
            actual_size = actual.get('size', 0)

            match = (actual_side == expected_side and
                    abs(actual_size - expected_size) < 0.01)

            return {
                'match': match,
                'actual': {
                    'side': actual_side,
                    'size': actual_size,
                },
                'expected': {
                    'side': expected_side,
                    'size': expected_size,
                },
            }
        except Exception as e:
            logger.error(f"仓位校验失败: {e}")
            return {
                'match': False,
                'actual': {'side': '', 'size': 0},
                'expected': {'side': expected_side, 'size': expected_size},
                'error': str(e),
            }

    def get_position_summary(self) -> Dict:
        """
        获取持仓摘要

        Returns:
            持仓摘要字典
        """
        positions = self.check_positions()

        total_pnl = 0
        summary = {
            'positions': [],
            'total_pnl': 0,
            'count': len(positions),
        }

        for pos in positions:
            pnl = pos.get('unrealized_pnl', 0)
            total_pnl += pnl

            summary['positions'].append({
                'symbol': pos.get('symbol', ''),
                'side': pos.get('side', ''),
                'size': pos.get('size', 0),
                'avg_price': pos.get('avg_price', 0),
                'leverage': pos.get('leverage', 1),
                'unrealized_pnl': pnl,
                'liq_price': pos.get('liq_price', 0),
            })

        summary['total_pnl'] = total_pnl
        return summary

    def notify_position_change(self, old_positions: List[Dict], new_positions: List[Dict]):
        """
        持仓变化通知

        Args:
            old_positions: 旧持仓
            new_positions: 新持仓
        """
        if not self.notifier:
            return

        old_set = {p.get('symbol', '') for p in old_positions}
        new_set = {p.get('symbol', '') for p in new_positions}

        # 新增持仓
        added = new_set - old_set
        for symbol in added:
            pos = next((p for p in new_positions if p.get('symbol') == symbol), None)
            if pos:
                logger.info(f"新增持仓: {symbol} {pos['side']} {pos['size']}张")

        # 减少持仓
        removed = old_set - new_set
        for symbol in removed:
            pos = next((p for p in old_positions if p.get('symbol') == symbol), None)
            if pos:
                logger.info(f"平仓: {symbol} {pos['side']} {pos['size']}张")
                if self.notifier:
                    pnl = pos.get('unrealized_pnl', 0)
                    self.notifier.notify_close_position(
                        symbol=symbol,
                        side=pos['side'],
                        size=pos['size'],
                        entry_price=pos['avg_price'],
                        exit_price=pos.get('current_price', 0),
                        pnl=pnl,
                        pnl_pct=0,  # TODO: 计算盈亏百分比
                    )

    def run_check(self) -> Dict:
        """
        执行一次完整检查

        Returns:
            检查结果
        """
        result = {
            'timestamp': datetime.now().isoformat(),
            'positions': [],
            'triggered': [],
            'errors': [],
        }

        # 1. 获取持仓
        positions = self.check_positions()
        result['positions'] = positions

        # 2. 检查止损/止盈
        try:
            triggered = self.check_stop_loss_take_profit(positions)
            result['triggered'] = triggered

            # 发送通知
            if triggered and self.notifier:
                for t in triggered:
                    if t['type'] == 'stop_loss':
                        pnl = (t['current_price'] - t['entry_price']) * t['size']
                        if t['side'] == 'short':
                            pnl = -pnl
                        self.notifier.notify_stop_loss(
                            symbol=t['symbol'],
                            side=t['side'],
                            size=t['size'],
                            entry_price=t['entry_price'],
                            stop_price=t['trigger_price'],
                            pnl=pnl,
                        )
                    elif t['type'] == 'take_profit':
                        pnl = (t['current_price'] - t['entry_price']) * t['size']
                        if t['side'] == 'short':
                            pnl = -pnl
                        self.notifier.notify_take_profit(
                            symbol=t['symbol'],
                            side=t['side'],
                            size=t['size'],
                            entry_price=t['entry_price'],
                            tp_price=t['trigger_price'],
                            pnl=pnl,
                        )
        except Exception as e:
            result['errors'].append(f"止损/止盈检查失败: {e}")

        # 3. 持仓变化检测
        if self._last_positions:
            self.notify_position_change(self._last_positions, positions)

        return result


# 全局单例
_monitor = None


def get_position_monitor(trader=None, db=None, notifier=None) -> PositionMonitor:
    """获取持仓监控器单例"""
    global _monitor
    if _monitor is None:
        if trader is None or db is None:
            raise ValueError("首次调用需要提供 trader 和 db 参数")
        _monitor = PositionMonitor(trader, db, notifier)
    return _monitor
