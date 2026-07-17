"""
风控模块

功能:
1. 仓位管理
2. 止损止盈
3. 回撤控制
4. 连败保护
5. 日亏损限制
"""

import numpy as np
import pandas as pd
import logging
from typing import Dict, Optional, Tuple
from dataclasses import dataclass

logger = logging.getLogger('quant.risk')
from datetime import datetime, timedelta


@dataclass
class RiskCheck:
    """风控检查结果"""
    allowed: bool           # 是否允许交易
    reason: str             # 原因
    position_size: float    # 建议仓位
    stop_loss: float        # 止损价
    take_profit: float      # 止盈价


class RiskManager:
    """
    风控管理器

    功能:
    1. 仓位管理 - 根据风险计算仓位
    2. 止损止盈 - 计算止损止盈价格
    3. 回撤控制 - 超过最大回撤时停止交易
    4. 连败保护 - 连续亏损时减少仓位
    5. 日亏损限制 - 单日亏损超过限制时停止交易
    """

    def __init__(
        self,
        # 仓位参数
        position_size: float = 0.5,
        leverage: float = 4.0,

        # 止损止盈参数
        stop_loss_pct: float = 0.02,
        trailing_stop_pct: float = 0.03,
        take_profit_pct: float = 0.04,
        trail_trigger_pct: float = 0.01,

        # 风控参数
        max_drawdown: float = 0.25,
        daily_loss_limit: float = 0.05,
        consecutive_loss_limit: int = 5,
        cooldown_hours: int = 24,
    ):
        # 仓位参数
        self.position_size = position_size
        self.leverage = leverage

        # 止损止盈参数
        self.stop_loss_pct = stop_loss_pct
        self.trailing_stop_pct = trailing_stop_pct
        self.take_profit_pct = take_profit_pct
        self.trail_trigger_pct = trail_trigger_pct

        # 风控参数
        self.max_drawdown = max_drawdown
        self.daily_loss_limit = daily_loss_limit
        self.consecutive_loss_limit = consecutive_loss_limit
        self.cooldown_hours = cooldown_hours

        # 状态
        self.initial_equity = 0
        self.peak_equity = 0
        self.current_equity = 0
        self.daily_start_equity = 0
        self.consecutive_losses = 0
        self.last_trade_time = None
        self.cooldown_until = None

    def init_equity(self, equity: float):
        """初始化权益"""
        self.initial_equity = equity
        self.peak_equity = equity
        self.current_equity = equity
        self.daily_start_equity = equity

    def update_equity(self, equity: float):
        """更新权益"""
        self.current_equity = equity
        if equity > self.peak_equity:
            self.peak_equity = equity

    def check_can_trade(self) -> RiskCheck:
        """
        检查是否可以交易

        风控只检查：
        1. 最大回撤
        2. 最大连败

        Returns:
            RiskCheck: 风控检查结果
        """
        # 检查回撤
        if self.peak_equity > 0:
            drawdown = (self.current_equity - self.peak_equity) / self.peak_equity
            if drawdown < -self.max_drawdown:
                return RiskCheck(
                    allowed=False,
                    reason=f'回撤超过限制: {drawdown*100:.1f}% > {self.max_drawdown*100:.0f}%',
                    position_size=0,
                    stop_loss=0,
                    take_profit=0,
                )

        # 检查连败
        if self.consecutive_losses >= self.consecutive_loss_limit:
            return RiskCheck(
                allowed=False,
                reason=f'连败超过限制: {self.consecutive_losses} >= {self.consecutive_loss_limit}',
                position_size=0,
                stop_loss=0,
                take_profit=0,
            )

        return RiskCheck(
            allowed=True,
            reason='风控检查通过',
            position_size=self.position_size,
            stop_loss=self.stop_loss_pct,
            take_profit=self.take_profit_pct,
        )

    def calc_position_size(self, entry_price: float, stop_loss_price: float) -> float:
        """
        计算仓位大小

        Args:
            entry_price: 入场价格
            stop_loss_price: 止损价格

        Returns:
            仓位大小 (0-1)
        """
        position_size = self.position_size

        # 连败时减少仓位（保护机制）
        if self.consecutive_losses >= 5:
            position_size *= 0.5
            logger.warning(f"连败 {self.consecutive_losses} 次，仓位减半: {position_size:.2%}")
        elif self.consecutive_losses >= 3:
            position_size *= 0.7
            logger.info(f"连败 {self.consecutive_losses} 次，仓位减少: {position_size:.2%}")

        return position_size

    def calc_stop_loss(self, entry_price: float, side: str) -> float:
        """
        计算止损价格

        Args:
            entry_price: 入场价格
            side: 方向 ('long' / 'short')

        Returns:
            止损价格
        """
        if side == 'long':
            return entry_price * (1 - self.stop_loss_pct)
        else:
            return entry_price * (1 + self.stop_loss_pct)

    def calc_take_profit(self, entry_price: float, side: str) -> float:
        """
        计算止盈价格

        Args:
            entry_price: 入场价格
            side: 方向 ('long' / 'short')

        Returns:
            止盈价格
        """
        if side == 'long':
            return entry_price * (1 + self.take_profit_pct)
        else:
            return entry_price * (1 - self.take_profit_pct)

    def update_trailing_stop(self, entry_price: float, current_price: float,
                            current_stop: float, side: str) -> float:
        """
        更新移动止损

        Args:
            entry_price: 入场价格
            current_price: 当前价格
            current_stop: 当前止损价
            side: 方向 ('long' / 'short')

        Returns:
            新的止损价格
        """
        if side == 'long':
            # 检查是否触发移动止损
            if current_price >= entry_price * (1 + self.trail_trigger_pct):
                # 移动止损到入场价（保本）
                new_stop = entry_price
                return max(current_stop, new_stop)
        else:
            if current_price <= entry_price * (1 - self.trail_trigger_pct):
                new_stop = entry_price
                return min(current_stop, new_stop)

        return current_stop

    def record_trade(self, pnl: float, trade_time: datetime = None):
        """
        记录交易结果

        Args:
            pnl: 盈亏比例
            trade_time: 交易时间
        """
        if trade_time is None:
            trade_time = datetime.now()

        self.last_trade_time = trade_time

        if pnl < 0:
            self.consecutive_losses += 1

            # 连败保护
            if self.consecutive_losses >= self.consecutive_loss_limit:
                self.cooldown_until = trade_time + timedelta(hours=self.cooldown_hours)
        else:
            self.consecutive_losses = 0

    def reset_daily(self):
        """重置每日统计"""
        self.daily_start_equity = self.current_equity

    def get_status(self) -> Dict:
        """获取风控状态"""
        drawdown = 0
        if self.peak_equity > 0:
            drawdown = (self.current_equity - self.peak_equity) / self.peak_equity

        daily_loss = 0
        if self.daily_start_equity > 0:
            daily_loss = (self.current_equity - self.daily_start_equity) / self.daily_start_equity

        return {
            'current_equity': self.current_equity,
            'peak_equity': self.peak_equity,
            'drawdown': drawdown,
            'daily_loss': daily_loss,
            'consecutive_losses': self.consecutive_losses,
            'cooldown_until': self.cooldown_until.isoformat() if self.cooldown_until else None,
            'can_trade': self.check_can_trade().allowed,
        }
