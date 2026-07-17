"""
交易接口基类

所有交易所接口必须继承此类并实现所有方法
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass
class Order:
    """订单"""
    symbol: str
    direction: str  # buy, sell
    size: float
    price: Optional[float] = None
    order_id: str = ''
    status: str = ''


@dataclass
class OrderResult:
    """下单结果"""
    success: bool
    order_id: str
    price: float
    size: float
    error: str


class BaseTrader(ABC):
    """交易接口基类"""

    name: str = "base"

    @abstractmethod
    def connect(self) -> bool:
        """连接交易所"""
        pass

    @abstractmethod
    def get_balance(self) -> Dict:
        """
        获取余额

        Returns:
            {'USDT': {'eq': float, 'avail_eq': float, 'frozen': float}}
        """
        pass

    @abstractmethod
    def get_position(self, symbol: str) -> Dict:
        """
        获取持仓

        Args:
            symbol: 标的（如 BTC）

        Returns:
            {'symbol': str, 'side': str, 'size': float, 'avg_price': float, ...}
        """
        pass

    @abstractmethod
    def get_all_positions(self) -> List[Dict]:
        """
        获取所有持仓

        Returns:
            持仓列表
        """
        pass

    @abstractmethod
    def place_order(self, symbol: str, direction: str, size: float,
                    price: Optional[float] = None, pos_side: Optional[str] = None) -> Order:
        """
        下单

        Args:
            symbol: 合约ID（如 BTC-USDT-SWAP）
            direction: buy/sell
            size: 数量（合约张数）
            price: 价格（None 为市价单）
            pos_side: 持仓方向（long/short，双向持仓模式需要）

        Returns:
            Order
        """
        pass

    @abstractmethod
    def cancel_order(self, symbol: str, order_id: str) -> bool:
        """
        撤单

        Args:
            symbol: 合约ID
            order_id: 订单ID

        Returns:
            是否成功
        """
        pass

    @abstractmethod
    def set_leverage(self, symbol: str, leverage: int, pos_side: Optional[str] = None) -> Dict:
        """
        设置杠杆

        Args:
            symbol: 合约ID
            leverage: 杠杆倍数
            pos_side: 持仓方向

        Returns:
            {'success': bool, 'lever': int, 'msg': str}
        """
        pass

    @abstractmethod
    def place_stop_loss(self, symbol: str, size: float, side: str,
                        pos_side: str, trigger_price: float) -> Dict:
        """
        设置固定止损

        Args:
            symbol: 合约ID
            size: 数量
            side: 平仓方向（buy/sell）
            pos_side: 持仓方向（long/short）
            trigger_price: 触发价格

        Returns:
            {'success': bool, 'algo_id': str, 'msg': str}
        """
        pass

    @abstractmethod
    def place_trailing_stop(self, symbol: str, size: float, side: str,
                            pos_side: str, callback_ratio: float,
                            active_price: Optional[float] = None) -> Dict:
        """
        设置移动止损

        Args:
            symbol: 合约ID
            size: 数量
            side: 平仓方向（buy/sell）
            pos_side: 持仓方向（long/short）
            callback_ratio: 回撤比例（如 0.03 = 3%）
            active_price: 激活价格（可选）

        Returns:
            {'success': bool, 'algo_id': str, 'msg': str}
        """
        pass

    @abstractmethod
    def get_position_mode(self) -> str:
        """
        获取持仓模式

        Returns:
            'long_short_mode' (双向) 或 'net_mode' (单向)
        """
        pass

    @abstractmethod
    def close_position(self, symbol: str, side: str, size: float,
                       pos_side: Optional[str] = None) -> Dict:
        """
        平仓

        Args:
            symbol: 合约ID
            side: 平仓方向（buy/sell）
            size: 数量
            pos_side: 持仓方向

        Returns:
            {'success': bool, 'order_id': str, 'msg': str}
        """
        pass

    @abstractmethod
    def get_open_orders(self, symbol: str = None) -> List[Dict]:
        """
        获取未成交订单

        Args:
            symbol: 合约ID（可选）

        Returns:
            订单列表
        """
        pass

    @abstractmethod
    def cancel_algo_order(self, symbol: str, algo_id: str) -> bool:
        """
        取消条件单

        Args:
            symbol: 合约ID
            algo_id: 条件单ID

        Returns:
            是否成功
        """
        pass

    def close(self):
        """关闭连接"""
        pass
