"""
交易执行器

功能:
1. 接收信号管理器的信号
2. 调用交易所 API
3. 管理订单状态
4. 记录交易
"""

import os
import sys
import time
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass

from .base_trader import BaseTrader, OrderResult


class TradeExecutor:
    """
    交易执行器

    功能:
    1. 接收信号
    2. 下单执行
    3. 订单管理
    4. 仓位同步
    """

    def __init__(
        self,
        trader: BaseTrader = None,
        api_key: str = None,
        secret_key: str = None,
        passphrase: str = None,
        use_demo: bool = False,
    ):
        # 如果传入了 trader 实例，直接使用
        if trader:
            self.trader = trader
        else:
            # 兼容旧代码：自动创建 OKXTrader
            from .okx_trader import OKXTrader
            self.trader = OKXTrader(
                api_key=api_key or os.getenv('OKX_API_KEY', ''),
                api_secret=secret_key or os.getenv('OKX_API_SECRET', ''),
                passphrase=passphrase or os.getenv('OKX_PASSPHRASE', ''),
                use_demo=use_demo,
            )
            if self.trader.api_key:
                print("OKX 交易器初始化成功")
            else:
                print("OKX API 配置不完整，使用模拟模式")
                self.trader = None

    def open_position(
        self,
        symbol: str,
        side: str,
        size: float,
        price: float = None,
        order_type: str = 'market',
        pos_side: str = None,
    ) -> OrderResult:
        """
        开仓

        Args:
            symbol: 交易对 (e.g., 'BTC-USDT-SWAP')
            side: 方向 ('buy' / 'sell')
            size: 数量（合约张数）
            price: 价格 (限价单)
            order_type: 订单类型 ('limit' / 'market')
            pos_side: 持仓方向 ('long' / 'short')，双向持仓模式需要

        Returns:
            OrderResult
        """
        if not self.trader:
            return OrderResult(
                success=False,
                order_id='',
                price=0,
                size=0,
                error='交易器未初始化',
            )

        try:
            # 使用 OKXTrader.place_order 统一接口
            order = self.trader.place_order(
                symbol=symbol,
                direction=side,
                size=size,
                price=price if order_type == 'limit' else None,
                pos_side=pos_side,
            )

            if order and order.order_id:
                return OrderResult(
                    success=True,
                    order_id=order.order_id,
                    price=order.price or price,
                    size=order.size or size,
                    error='',
                )
            else:
                return OrderResult(
                    success=False,
                    order_id='',
                    price=0,
                    size=0,
                    error='下单失败',
                )

        except Exception as e:
            return OrderResult(
                success=False,
                order_id='',
                price=0,
                size=0,
                error=str(e),
            )

    def close_position(
        self,
        symbol: str,
        side: str,
        size: float,
        pos_side: str = None,
    ) -> OrderResult:
        """
        平仓

        Args:
            symbol: 交易对
            side: 方向 ('buy' / 'sell')
            size: 数量
            pos_side: 持仓方向 ('long' / 'short')，双向持仓模式需要

        Returns:
            OrderResult
        """
        if not self.trader:
            return OrderResult(
                success=False,
                order_id='',
                price=0,
                size=0,
                error='交易器未初始化',
            )

        try:
            result = self.trader.close_position(symbol, side, size, pos_side)

            if result and result.get('success'):
                return OrderResult(
                    success=True,
                    order_id=result.get('order_id', ''),
                    price=result.get('price', 0),
                    size=result.get('size', size),
                    error='',
                )
            else:
                return OrderResult(
                    success=False,
                    order_id='',
                    price=0,
                    size=0,
                    error=result.get('error', '平仓失败'),
                )

        except Exception as e:
            return OrderResult(
                success=False,
                order_id='',
                price=0,
                size=0,
                error=str(e),
            )

    def get_position(self, symbol: str) -> Dict:
        """
        获取持仓

        Args:
            symbol: 交易对

        Returns:
            持仓信息
        """
        if not self.trader:
            return {'size': 0, 'side': '', 'avg_price': 0}

        try:
            positions = self.trader.get_all_positions()
            for pos in positions:
                if pos.get('inst_id') == symbol:
                    return {
                        'size': pos.get('size', 0),
                        'side': pos.get('side', ''),
                        'avg_price': pos.get('avg_price', 0),
                    }
            return {'size': 0, 'side': '', 'avg_price': 0}
        except Exception as e:
            print(f"获取持仓失败: {e}")
            return {'size': 0, 'side': '', 'avg_price': 0}

    def get_balance(self) -> Dict:
        """
        获取余额

        Returns:
            余额信息
        """
        if not self.trader:
            return {'USDT': {'eq': 0}}

        try:
            return self.trader.get_balance()
        except Exception as e:
            print(f"获取余额失败: {e}")
            return {'USDT': {'eq': 0}}

    def get_all_positions(self) -> List[Dict]:
        """
        获取所有持仓

        Returns:
            持仓列表
        """
        if not self.trader:
            return []

        try:
            return self.trader.get_all_positions()
        except Exception as e:
            print(f"获取持仓失败: {e}")
            return []

    def place_stop_loss(
        self,
        symbol: str,
        side: str,
        size: float,
        stop_price: float,
        pos_side: str = None,
    ) -> OrderResult:
        """
        设置止损单

        Args:
            symbol: 交易对
            side: 方向 ('buy' / 'sell')
            size: 数量
            stop_price: 止损价格
            pos_side: 持仓方向 ('long' / 'short')，双向持仓模式需要

        Returns:
            OrderResult
        """
        if not self.trader:
            return OrderResult(
                success=False,
                order_id='',
                price=0,
                size=0,
                error='交易器未初始化',
            )

        try:
            result = self.trader.place_stop_loss(
                symbol, size, side, pos_side or 'long', stop_price
            )

            if result and result.get('success'):
                return OrderResult(
                    success=True,
                    order_id=result.get('order_id', ''),
                    price=stop_price,
                    size=size,
                    error='',
                )
            else:
                return OrderResult(
                    success=False,
                    order_id='',
                    price=0,
                    size=0,
                    error=result.get('error', '止损单设置失败'),
                )

        except Exception as e:
            return OrderResult(
                success=False,
                order_id='',
                price=0,
                size=0,
                error=str(e),
            )

    def place_trailing_stop(
        self,
        symbol: str,
        side: str,
        size: float,
        pos_side: str,
        callback_ratio: float = 0.03,
        active_price: float = None,
    ) -> OrderResult:
        """
        设置移动止损

        Args:
            symbol: 交易对
            side: 方向 ('buy' / 'sell')
            size: 数量
            pos_side: 持仓方向 ('long' / 'short')
            callback_ratio: 回撤比例 (0.03 = 3%)
            active_price: 激活价格（可选）

        Returns:
            OrderResult
        """
        if not self.trader:
            return OrderResult(
                success=False,
                order_id='',
                price=0,
                size=0,
                error='交易器未初始化',
            )

        try:
            result = self.trader.place_trailing_stop(
                symbol=symbol,
                size=size,
                side=side,
                pos_side=pos_side,
                callback_ratio=callback_ratio,
                active_price=active_price,
            )

            if result and result.get('success'):
                return OrderResult(
                    success=True,
                    order_id=result.get('algo_id', ''),
                    price=active_price or 0,
                    size=size,
                    error='',
                )
            else:
                return OrderResult(
                    success=False,
                    order_id='',
                    price=0,
                    size=0,
                    error=result.get('msg', '移动止损设置失败'),
                )

        except Exception as e:
            return OrderResult(
                success=False,
                order_id='',
                price=0,
                size=0,
                error=str(e),
            )

    def cancel_order(self, symbol: str, order_id: str) -> bool:
        """
        取消订单

        Args:
            symbol: 交易对
            order_id: 订单ID

        Returns:
            是否成功
        """
        if not self.trader:
            return False

        try:
            return self.trader.cancel_order(symbol, order_id)
        except Exception as e:
            print(f"取消订单失败: {e}")
            return False

    def get_open_orders(self, symbol: str) -> List[Dict]:
        """
        获取未完成订单

        Args:
            symbol: 交易对

        Returns:
            订单列表
        """
        if not self.trader:
            return []

        try:
            return self.trader.get_pending_algo_orders(symbol)
        except Exception as e:
            print(f"获取订单失败: {e}")
            return []
