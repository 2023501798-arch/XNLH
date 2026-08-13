"""
仓位管理器

三种模式:
1. Fixed: 固定仓位比例
2. Volatility: 根据波动率调整 (ATR)
3. Kelly: 凯利公式 (需要历史胜率/盈亏比)

用法:
    from risk.position_sizer import PositionSizer
    sizer = PositionSizer(mode='volatility', max_pos=0.5)
    size = sizer.calculate(equity=1000, price=60000, atr=1500, leverage=5)
"""

import numpy as np
from typing import Optional
from dataclasses import dataclass


@dataclass
class PositionResult:
    """仓位计算结果"""
    pos_size_pct: float     # 仓位占比 (0-1)
    notional: float         # 名义价值
    contracts: float        # 合约张数
    margin: float           # 保证金
    risk_per_trade: float   # 每笔风险金额
    stop_loss_pct: float    # 止损百分比


class PositionSizer:
    """仓位管理器"""

    def __init__(
        self,
        mode: str = 'volatility',    # fixed / volatility / kelly
        max_pos: float = 0.5,        # 最大仓位占比
        max_risk_pct: float = 0.02,  # 每笔最大风险 (权益的 2%)
        max_leverage: float = 5.0,   # 最大杠杆
        contract_size: float = 0.01, # BTC 合约大小
    ):
        self.mode = mode
        self.max_pos = max_pos
        self.max_risk_pct = max_risk_pct
        self.max_leverage = max_leverage
        self.contract_size = contract_size

    def calculate(
        self,
        equity: float,
        price: float,
        atr: float = 0,
        leverage: float = 1.0,
        win_rate: float = 0.55,
        avg_win: float = 0.02,
        avg_loss: float = 0.02,
    ) -> PositionResult:
        """
        计算仓位

        Args:
            equity: 账户权益
            price: 当前价格
            atr: ATR (波动率模式需要)
            leverage: 杠杆
            win_rate: 胜率 (Kelly 模式需要)
            avg_win: 平均盈利 (Kelly 模式需要)
            avg_loss: 平均亏损 (Kelly 模式需要)

        Returns:
            PositionResult
        """
        if self.mode == 'fixed':
            return self._fixed(equity, price, leverage)
        elif self.mode == 'volatility':
            return self._volatility(equity, price, atr, leverage)
        elif self.mode == 'kelly':
            return self._kelly(equity, price, leverage, win_rate, avg_win, avg_loss)
        else:
            return self._fixed(equity, price, leverage)

    def _fixed(self, equity, price, leverage) -> PositionResult:
        """固定仓位"""
        pos_pct = min(self.max_pos, self.max_leverage / leverage)
        notional = equity * pos_pct * leverage
        contracts = notional / price / self.contract_size
        margin = notional / leverage
        stop_pct = self.max_risk_pct / pos_pct if pos_pct > 0 else 0.02

        return PositionResult(
            pos_size_pct=pos_pct,
            notional=notional,
            contracts=round(contracts, 2),
            margin=margin,
            risk_per_trade=equity * self.max_risk_pct,
            stop_loss_pct=round(stop_pct * 100, 2),
        )

    def _volatility(self, equity, price, atr, leverage) -> PositionResult:
        """波动率调整仓位 (ATR-based)"""
        if atr <= 0:
            return self._fixed(equity, price, leverage)

        # 止损距离 = 2 * ATR
        stop_distance = 2 * atr
        stop_pct = stop_distance / price

        # 每笔风险 = 权益 * max_risk_pct
        risk_amount = equity * self.max_risk_pct

        # 仓位 = 风险金额 / 止损距离
        notional = risk_amount / stop_pct
        pos_pct = notional / (equity * leverage)

        # 限制最大仓位
        pos_pct = min(pos_pct, self.max_pos, self.max_leverage / leverage)
        notional = equity * pos_pct * leverage
        contracts = notional / price / self.contract_size
        margin = notional / leverage

        return PositionResult(
            pos_size_pct=round(pos_pct, 4),
            notional=round(notional, 2),
            contracts=round(contracts, 2),
            margin=round(margin, 2),
            risk_per_trade=round(risk_amount, 2),
            stop_loss_pct=round(stop_pct * 100, 2),
        )

    def _kelly(self, equity, price, leverage, win_rate, avg_win,
               avg_loss) -> PositionResult:
        """凯利公式仓位"""
        if avg_loss == 0:
            return self._fixed(equity, price, leverage)

        # Kelly: f = (p * b - q) / b
        # p = win_rate, q = 1-p, b = avg_win/avg_loss
        p = win_rate
        q = 1 - p
        b = abs(avg_win / avg_loss)
        kelly = (p * b - q) / b if b > 0 else 0

        # Half-Kelly (更保守)
        kelly = max(0, kelly * 0.5)

        pos_pct = min(kelly, self.max_pos, self.max_leverage / leverage)
        notional = equity * pos_pct * leverage
        contracts = notional / price / self.contract_size
        margin = notional / leverage
        stop_pct = self.max_risk_pct / pos_pct if pos_pct > 0 else 0.02

        return PositionResult(
            pos_size_pct=round(pos_pct, 4),
            notional=round(notional, 2),
            contracts=round(contracts, 2),
            margin=round(margin, 2),
            risk_per_trade=round(equity * self.max_risk_pct, 2),
            stop_loss_pct=round(stop_pct * 100, 2),
        )
